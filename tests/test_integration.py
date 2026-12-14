import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from contextlib import contextmanager
import grpc
import pytest
from debugmesh.generated import debugmesh_pb2 as pb, debugmesh_pb2_grpc as rpc

ROOT=Path(__file__).resolve().parents[1]


def freeport():
    s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close();return port


@contextmanager
def processes(commands):
    env={**os.environ,'PYTHONPATH':str(ROOT/'src'),'PYTHONUNBUFFERED':'1'}
    ps=[]
    try:
        for cmd in commands:
            p=subprocess.Popen([sys.executable,'-m','debugmesh',*cmd],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env)
            ps.append(p)
        yield ps
    finally:
        for p in ps:
            if p.poll() is None:p.terminate()
        for p in ps:
            try:p.wait(timeout=3)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)


def ready(addr,timeout=4):
    with grpc.insecure_channel(addr) as ch:
        grpc.channel_ready_future(ch).result(timeout=timeout)


def submit(addr,lines):
    with grpc.insecure_channel(addr) as ch:
        return rpc.CoordinatorServiceStub(ch).SubmitLogs(pb.SubmitLogsRequest(meta=pb.Envelope(sender_id='pytest',logical_timestamp=2),source='integration',lines=[pb.LogLine(line_number=i,text=line) for i,line in enumerate(lines,1)]),timeout=3)


def status(addr,analysis_id):
    with grpc.insecure_channel(addr) as ch:
        return rpc.CoordinatorServiceStub(ch).GetAnalysisStatus(pb.GetAnalysisStatusRequest(meta=pb.Envelope(sender_id='pytest',logical_timestamp=3),analysis_id=analysis_id),timeout=3)


def wait_done(addr,analysis_id,timeout=8):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        s=status(addr,analysis_id)
        if s.state in (pb.ANALYSIS_COMPLETED,pb.ANALYSIS_FAILED): return s
        time.sleep(.05)
    pytest.fail('Analysis did not finish')


def test_multiworker_rpc_lamport_and_error_handling():
    a,b,c,co=[f'127.0.0.1:{freeport()}' for _ in range(4)]
    commands=[['worker','--id',name,'--bind',addr,'--delay','0.2'] for name,addr in [('A',a),('B',b),('C',c)]]
    commands += [['coordinator','--id','coord','--bind',co,'--priority','20','--workers',','.join([a,b,c]),'--batch-size','1']]
    with processes(commands):
        for addr in [a,b,c,co]:ready(addr)
        # Leader election is asynchronous; wait for startup.
        deadline=time.monotonic()+4
        while True:
            try:
                result=submit(co,['ModuleNotFoundError foo','FAILED tests/test_x.py','connection refused host'])
                break
            except grpc.RpcError as exc:
                if exc.code()!=grpc.StatusCode.FAILED_PRECONDITION or time.monotonic()>deadline:raise
                time.sleep(.1)
        s=wait_done(co,result.analysis_id)
        assert s.state==pb.ANALYSIS_COMPLETED and len(s.findings)==3
        assert {f.worker_id for f in s.findings}=={'A','B','C'}
        assert all(f.logical_timestamp>0 for f in s.findings)
        assert s.meta.logical_timestamp>result.meta.logical_timestamp
        with grpc.insecure_channel(co) as ch:
            stub=rpc.CoordinatorServiceStub(ch)
            with pytest.raises(grpc.RpcError) as ex:
                stub.SubmitLogs(pb.SubmitLogsRequest(meta=pb.Envelope(sender_id='pytest'),source='empty'),timeout=2)
            assert ex.value.code()==grpc.StatusCode.INVALID_ARGUMENT
            with pytest.raises(grpc.RpcError) as ex:
                stub.GetAnalysisStatus(pb.GetAnalysisStatusRequest(meta=pb.Envelope(sender_id='pytest'),analysis_id='unknown'),timeout=2)
            assert ex.value.code()==grpc.StatusCode.NOT_FOUND


def test_unavailable_worker_reports_failure():
    port=freeport();co=f'127.0.0.1:{port}';missing=f'127.0.0.1:{freeport()}'
    with processes([['coordinator','--id','coord','--bind',co,'--priority','20','--workers',missing,'--worker-timeout','0.3']]):
        ready(co)
        deadline=time.monotonic()+4
        while True:
            try:r=submit(co,['ERROR test failure']);break
            except grpc.RpcError as exc:
                if exc.code()!=grpc.StatusCode.FAILED_PRECONDITION or time.monotonic()>deadline:raise
                time.sleep(.1)
        s=wait_done(co,r.analysis_id)
        assert s.state==pb.ANALYSIS_FAILED
        assert 'UNAVAILABLE' in s.error or 'DEADLINE_EXCEEDED' in s.error


def test_bully_election_and_failover():
    high=f'127.0.0.1:{freeport()}';low=f'127.0.0.1:{freeport()}';worker=f'127.0.0.1:{freeport()}'
    cmds=[['worker','--id','worker','--bind',worker],
          ['coordinator','--id','high','--bind',high,'--priority','20','--peers',f'low@10@{low}','--workers',worker,'--election-timeout','0.3'],
          ['coordinator','--id','low','--bind',low,'--priority','10','--peers',f'high@20@{high}','--workers',worker,'--election-timeout','0.3']]
    with processes(cmds) as ps:
        for a in [high,low,worker]: ready(a)
        # Eventually high should be leader and low should reject writes.
        deadline=time.monotonic()+9
        while True:
            try:
                accepted=submit(high,['FAILED tests/test_y.py'])
                with pytest.raises(grpc.RpcError) as err:submit(low,['FAILED tests/test_z.py'])
                if err.value.code()==grpc.StatusCode.FAILED_PRECONDITION:break
            except grpc.RpcError:pass
            if time.monotonic()>deadline:pytest.fail('High priority leader did not converge')
            time.sleep(.15)
        assert wait_done(high,accepted.analysis_id).state==pb.ANALYSIS_COMPLETED
        ps[1].terminate();ps[1].wait(timeout=3)
        deadline=time.monotonic()+9
        while True:
            try:
                r=submit(low,['ERROR compilation failed'])
                break
            except grpc.RpcError as exc:
                if exc.code()!=grpc.StatusCode.FAILED_PRECONDITION or time.monotonic()>deadline:raise
                time.sleep(.1)
        assert wait_done(low,r.analysis_id).state==pb.ANALYSIS_COMPLETED

        # When the original higher-priority coordinator returns, it must
        # supersede the temporary leader and be announced to the lower peer.
        env={**os.environ,'PYTHONPATH':str(ROOT/'src'),'PYTHONUNBUFFERED':'1'}
        restarted=subprocess.Popen([sys.executable,'-m','debugmesh',*cmds[1]],
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env)
        ps.append(restarted)
        ready(high)
        deadline=time.monotonic()+9
        while True:
            try:
                promoted=submit(high,['FAILED tests/again.py'])
                # During convergence, the former leader can briefly keep its
                # old role; success is eventual rejection after announcement.
                try:
                    submit(low,['FAILED tests/not-leader-again.py'])
                except grpc.RpcError as exc:
                    if exc.code()==grpc.StatusCode.FAILED_PRECONDITION:
                        break
                    raise
            except grpc.RpcError:
                pass
            if time.monotonic()>deadline:
                pytest.fail('Returning higher-priority node failed to reclaim leadership')
            time.sleep(.1)
        assert wait_done(high,promoted.analysis_id).state==pb.ANALYSIS_COMPLETED


def test_many_concurrent_analyses_do_not_starve_worker_dispatch():
    """Regression: analysis runners cannot exhaust the RPC task executor."""
    worker=f'127.0.0.1:{freeport()}'
    coordinator=f'127.0.0.1:{freeport()}'
    cmds=[['worker','--id','w1','--bind',worker,'--delay','0.15'],
          ['coordinator','--id','main','--bind',coordinator,'--priority','20',
           '--workers',worker,'--batch-size','1','--worker-timeout','1.8']]
    with processes(cmds):
        ready(worker); ready(coordinator)
        for i in range(50):
            try:
                ready_job=submit(coordinator,['FAILED tests/smoke.py'])
                break
            except grpc.RpcError as exc:
                if exc.code()!=grpc.StatusCode.FAILED_PRECONDITION:
                    raise
                time.sleep(0.05)
        else:
            pytest.fail('Coordinator did not elect itself')
        assert wait_done(coordinator,ready_job.analysis_id).state==pb.ANALYSIS_COMPLETED

        with ThreadPoolExecutor(max_workers=20) as pool:
            accepted=list(pool.map(lambda i:submit(coordinator,[f'FAILED tests/test_{i}.py']),range(20)))

        for job in accepted:
            result=wait_done(coordinator,job.analysis_id,timeout=12)
            assert result.state==pb.ANALYSIS_COMPLETED, result.error
            assert len(result.findings)==1


def test_lower_priority_stale_announcement_is_rejected():
    """A running higher-priority candidate must never demote itself for a stale announcement."""
    high=f'127.0.0.1:{freeport()}'
    low=f'127.0.0.1:{freeport()}'
    worker=f'127.0.0.1:{freeport()}'
    cmds=[['worker','--id','w1','--bind',worker],
          ['coordinator','--id','high','--bind',high,'--priority','20',
           '--peers',f'low@10@{low}','--workers',worker,'--election-timeout','0.3'],
          ['coordinator','--id','low','--bind',low,'--priority','10',
           '--peers',f'high@20@{high}','--workers',worker,'--election-timeout','0.3']]
    with processes(cmds):
        for address in [high,low,worker]:
            ready(address)
        deadline=time.monotonic()+8
        while True:
            try:
                job=submit(high,['FAILED tests/leader.py'])
                with pytest.raises(grpc.RpcError) as error:
                    submit(low,['FAILED tests/not-leader.py'])
                assert error.value.code()==grpc.StatusCode.FAILED_PRECONDITION
                break
            except (grpc.RpcError,AssertionError):
                if time.monotonic()>deadline:
                    pytest.fail('Initial leader election did not converge')
                time.sleep(.1)
        assert wait_done(high,job.analysis_id).state==pb.ANALYSIS_COMPLETED

        with grpc.insecure_channel(high) as channel:
            election=rpc.ElectionServiceStub(channel)
            ack=election.AnnounceLeader(pb.LeaderAnnouncement(
                meta=pb.Envelope(sender_id='low',logical_timestamp=15),
                leader_id='low',leader_priority=10,term=15),timeout=2)
        assert not ack.accepted, 'High priority coordinator accepted a stale lower-priority leader'
        assert wait_done(high,submit(high,['FAILED tests/still-leader.py']).analysis_id).state==pb.ANALYSIS_COMPLETED


def test_worker_findings_happen_before_final_coordinator_response():
    worker=f'127.0.0.1:{freeport()}'
    coord=f'127.0.0.1:{freeport()}'
    cmds=[['worker','--id','worker','--bind',worker],
          ['coordinator','--id','coord','--bind',coord,'--priority','20','--workers',worker]]
    with processes(cmds):
        ready(worker);ready(coord)
        deadline=time.monotonic()+4
        while True:
            try: accepted=submit(coord,['FAILED tests/timestamp.py']);break
            except grpc.RpcError as exc:
                if exc.code()!=grpc.StatusCode.FAILED_PRECONDITION or time.monotonic()>deadline:
                    raise
                time.sleep(.1)
        result=wait_done(coord,accepted.analysis_id)
        assert result.state==pb.ANALYSIS_COMPLETED
        assert result.findings
        # The coordinator can only respond COMPLETED after receiving worker findings.
        assert all(f.logical_timestamp < result.meta.logical_timestamp for f in result.findings)


def test_election_rejects_mismatched_candidate_priority():
    high=f'127.0.0.1:{freeport()}'
    low=f'127.0.0.1:{freeport()}'
    absent_worker=f'127.0.0.1:{freeport()}'
    commands=[['coordinator','--id','high','--bind',high,'--priority','20',
               '--peers',f'low@10@{low}','--workers',absent_worker,'--election-timeout','0.2']]
    with processes(commands):
        ready(high)
        with grpc.insecure_channel(high) as ch:
            election=rpc.ElectionServiceStub(ch)
            with pytest.raises(grpc.RpcError) as exc:
                election.Election(pb.ElectionRequest(
                    meta=pb.Envelope(sender_id='low',logical_timestamp=4),
                    candidate_priority=99),timeout=2)
            assert exc.value.code()==grpc.StatusCode.INVALID_ARGUMENT


def submit_to_elected_coordinator(address, lines):
    deadline = time.monotonic() + 4
    while True:
        try:
            return submit(address, lines)
        except grpc.RpcError as exc:
            if exc.code() != grpc.StatusCode.FAILED_PRECONDITION or time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


@pytest.mark.parametrize("failure", ["stopped_worker", "deadline"])
def test_worker_reassignment_returns_one_result(failure):
    first, second, coord = [f'127.0.0.1:{freeport()}' for _ in range(3)]
    delay = '1.5' if failure == 'deadline' else '0'
    commands = [
        ['worker', '--id', 'first', '--bind', first, '--delay', delay],
        ['worker', '--id', 'second', '--bind', second],
        ['coordinator', '--id', 'coord', '--bind', coord, '--priority', '20',
         '--workers', f'{first},{second}', '--batch-size', '1',
         '--worker-timeout', '0.5', '--max-task-attempts', '2'],
    ]
    with processes(commands) as ps:
        for address in (first, second, coord):
            ready(address)
        if failure == 'stopped_worker':
            ps[0].terminate()
            ps[0].wait(timeout=3)
        submitted = submit_to_elected_coordinator(coord, ['FAILED tests/test_retry.py'])
        result = wait_done(coord, submitted.analysis_id)
        assert result.state == pb.ANALYSIS_COMPLETED, result.error
        assert not result.error
        [finding] = result.findings
        assert finding.worker_id == 'second'
        assert finding.task_id == f'{submitted.analysis_id}:0'
        assert list(finding.evidence) == ['line 1: FAILED tests/test_retry.py']


def test_retry_limit_is_enforced_when_both_workers_are_offline():
    with socket.socket() as one, socket.socket() as two:
        for endpoint in (one, two):
            endpoint.bind(('127.0.0.1', 0))
        missing = [f'127.0.0.1:{endpoint.getsockname()[1]}' for endpoint in (one, two)]
        coord = f'127.0.0.1:{freeport()}'
        command = ['coordinator', '--id', 'coord', '--bind', coord, '--priority', '20',
                   '--workers', ','.join(missing), '--worker-timeout', '0.3',
                   '--max-task-attempts', '3']
        with processes([command]):
            ready(coord)
            submitted = submit_to_elected_coordinator(coord, ['FAILED tests/test_offline.py'])
            result = wait_done(coord, submitted.analysis_id)
            assert result.state == pb.ANALYSIS_FAILED
            assert not result.findings
            assert result.error.startswith(f'{submitted.analysis_id}:0:')
            assert result.error.count(missing[0]) == 2
            assert result.error.count(missing[1]) == 1


def test_adaptive_batches_preserve_findings_and_use_both_workers():
    first, second, coord = [f'127.0.0.1:{freeport()}' for _ in range(3)]
    commands = [
        ['worker', '--id', 'first', '--bind', first],
        ['worker', '--id', 'second', '--bind', second],
        ['coordinator', '--id', 'coord', '--bind', coord, '--priority', '20',
         '--workers', f'{first},{second}', '--batch-size', 'auto'],
    ]
    with processes(commands):
        for address in (first, second, coord):
            ready(address)
        contents = [f'FAILED tests/test_{i}.py' for i in range(40)]
        for _ in range(2):
            submitted = submit_to_elected_coordinator(coord, contents)
            result = wait_done(coord, submitted.analysis_id)
            assert result.state == pb.ANALYSIS_COMPLETED, result.error
            assert {item.worker_id for item in result.findings} == {'first', 'second'}
            assert len(result.findings) == len(contents)
            assert {item.evidence[0] for item in result.findings} == {
                f'line {i}: {line}' for i, line in enumerate(contents, 1)
            }
