#!/usr/bin/env python3
"""Compare local sequential analysis with the DebugMesh gRPC path."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import hashlib
from itertools import count
import json
import logging
import math
from pathlib import Path
import platform
import statistics
import sys
import time

import grpc

from debugmesh.analyzer import analyze
from debugmesh.common import Node
from debugmesh.coordinator import Coordinator
from debugmesh.generated import debugmesh_pb2 as pb, debugmesh_pb2_grpc as rpc
from debugmesh.worker import Worker


def positive_int(value):
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("deve ser pelo menos 1")
    return result


def nonnegative_int(value):
    result = int(value)
    if result < 0:
        raise argparse.ArgumentTypeError("não pode ser negativo")
    return result


def positive_float(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("deve ser positivo e finito")
    return result


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local-smoke", action="store_true",
                      help="gRPC em loopback no mesmo processo; só valida a execução")
    mode.add_argument("--coordinator", metavar="HOST:PORT",
                      help="coordenador líder de um cluster já iniciado")
    parser.add_argument("--layout", choices=("single-host", "multi-host"),
                        help="topologia declarada pelo operador para --coordinator")
    parser.add_argument("--file", type=Path, default=Path("samples/ci_pipeline.log"))
    parser.add_argument("--input-copies", type=positive_int, default=1,
                        help="número de cópias das linhas do mesmo arquivo")
    parser.add_argument("--repeats", type=positive_int, default=5)
    parser.add_argument("--warmups", type=nonnegative_int, default=1)
    parser.add_argument("--timeout-s", type=positive_float, default=30.0)
    parser.add_argument("--poll-ms", type=positive_float, default=2.0)
    parser.add_argument("--min-workers", type=positive_int, default=1,
                        help="mínimo de workers distintos visíveis nos diagnósticos em cada rodada")
    parser.add_argument("--smoke-workers", type=positive_int, default=2)
    parser.add_argument("--smoke-batch-size", type=positive_int, default=3)
    parser.add_argument("--output", type=Path, help="salvar o mesmo JSON em arquivo novo")
    args = parser.parse_args(argv)
    if args.coordinator and not args.layout:
        parser.error("--coordinator exige --layout single-host ou multi-host")
    if args.local_smoke and args.layout:
        parser.error("--local-smoke não usa --layout")
    if args.local_smoke and args.min_workers > args.smoke_workers:
        parser.error("--min-workers é maior que a quantidade de workers do smoke")
    return args


def signature(findings):
    # Exclui somente metadados de distribuição e ordenação; retém multiplicidade.
    return Counter(
        (item.category, tuple(item.evidence), item.root_cause_hypothesis,
         item.suggested_fix, item.suggested_test, item.confidence)
        for item in findings
    )


def read_workload(path, copies):
    raw = path.read_bytes()
    with path.open(encoding="utf-8") as stream:
        entries = [line.rstrip("\n") for line in stream]
    if not entries:
        raise ValueError("arquivo de entrada vazio")
    lines = [pb.LogLine(line_number=i, text=line)
             for i, line in enumerate(entries * copies, 1)]
    return lines, hashlib.sha256(raw).hexdigest()


@contextmanager
def local_coordinator(args):
    """Use the actual RPC servicers with local ports and no external state."""
    with ExitStack() as resources:
        def worker_server(work_id):
            executor = resources.enter_context(ThreadPoolExecutor(max_workers=8))
            server = grpc.server(executor)
            rpc.add_WorkerServiceServicer_to_server(Worker(work_id), server)
            port = server.add_insecure_port("127.0.0.1:0")
            if not port:
                raise RuntimeError("não foi possível abrir uma porta local para worker")
            server.start()
            resources.callback(lambda: server.stop(0).wait())
            return f"127.0.0.1:{port}"

        workers = [worker_server(f"smoke-worker-{i + 1}")
                   for i in range(args.smoke_workers)]
        executor = resources.enter_context(ThreadPoolExecutor(max_workers=16))
        server = grpc.server(executor)
        port = server.add_insecure_port("127.0.0.1:0")
        if not port:
            raise RuntimeError("não foi possível abrir uma porta local para coordenador")
        address = f"127.0.0.1:{port}"
        co = Coordinator("smoke-coordinator", address, 10, [], workers,
                         batch_size=args.smoke_batch_size)
        resources.callback(co.close)
        rpc.add_CoordinatorServiceServicer_to_server(co, server)
        rpc.add_ElectionServiceServicer_to_server(co, server)
        server.start()
        resources.callback(lambda: server.stop(0).wait())
        co.run_election()
        yield address


def distributed(stub, client, lines, args):
    deadline = time.perf_counter() + args.timeout_s

    def remaining():
        seconds = deadline - time.perf_counter()
        if seconds <= 0:
            raise TimeoutError("análise distribuída não concluiu no tempo configurado")
        return seconds

    response = stub.SubmitLogs(
        pb.SubmitLogsRequest(meta=client.send(), source=args.file.name, lines=lines),
        timeout=remaining(),
    )
    client.receive(response.meta)
    while True:
        result = stub.GetAnalysisStatus(
            pb.GetAnalysisStatusRequest(meta=client.send(), analysis_id=response.analysis_id),
            timeout=remaining(),
        )
        client.receive(result.meta)
        if result.state == pb.ANALYSIS_COMPLETED:
            return result.findings
        if result.state == pb.ANALYSIS_FAILED:
            raise RuntimeError(f"análise distribuída falhou: {result.error}")
        time.sleep(min(args.poll_ms / 1000, remaining()))


def measure(operation):
    start = time.perf_counter()
    value = operation()
    return time.perf_counter() - start, value


def run(args):
    lines, file_hash = read_workload(args.file, args.input_copies)
    rows = []
    worker_ids = set()
    client = Node("benchmark")
    with ExitStack() as resources:
        address = (resources.enter_context(local_coordinator(args))
                   if args.local_smoke else args.coordinator)
        channel = resources.enter_context(grpc.insecure_channel(address))
        grpc.channel_ready_future(channel).result(timeout=args.timeout_s)
        stub = rpc.CoordinatorServiceStub(channel)

        def seq():
            return analyze(lines, "local-analysis", "local-worker", count(1).__next__)

        def dist():
            return distributed(stub, client, lines, args)

        for i in range(args.warmups + args.repeats):
            order = ("local", "distributed") if i % 2 == 0 else ("distributed", "local")
            operations = {"local": seq, "distributed": dist}
            results = {kind: measure(operations[kind]) for kind in order}
            local_time, local_findings = results["local"]
            dist_time, dist_findings = results["distributed"]
            expected, received = signature(local_findings), signature(dist_findings)
            if expected != received:
                raise RuntimeError(
                    f"diagnósticos divergiram na rodada {i + 1}: "
                    f"{sum((expected - received).values())} ausentes, "
                    f"{sum((received - expected).values())} extras"
                )
            observed = {item.worker_id for item in dist_findings if item.worker_id}
            if len(observed) < args.min_workers:
                raise RuntimeError(
                    f"rodada {i + 1}: {len(observed)} worker(s) visíveis nos diagnósticos; "
                    "use entrada com diagnósticos em mais lotes ou confira o cluster"
                )
            if i < args.warmups:
                continue
            worker_ids.update(observed)
            rows.append({
                "order": order, "local_s": local_time, "distributed_s": dist_time,
                "finding_count": len(local_findings), "workers_with_findings": sorted(observed),
            })

    local = statistics.median(row["local_s"] for row in rows)
    remote = statistics.median(row["distributed_s"] for row in rows)
    return {
        "schema_version": 1,
        "layout": "local-smoke" if args.local_smoke else args.layout,
        "layout_is_verified": False,
        "client_platform": platform.platform(),
        "python_version": platform.python_version(),
        "grpc_version": grpc.__version__,
        "input_file": args.file.name,
        "input_sha256": file_hash,
        "input_copies": args.input_copies,
        "line_count": len(lines),
        "warmups": args.warmups,
        "repeats": args.repeats,
        "timeout_s": args.timeout_s,
        "poll_ms": args.poll_ms,
        "workers_with_findings": sorted(worker_ids),
        "local_median_s": local,
        "distributed_median_s": remote,
        "speedup": local / remote,
        "semantic_match_all_rounds": True,
        "runs": rows,
    }


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    try:
        output = json.dumps(run(args), ensure_ascii=False, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as handle:
                handle.write(output)
        sys.stdout.write(output)
        return 0
    except grpc.RpcError as exc:
        print(f"gRPC {exc.code().name}: {exc.details()}", file=sys.stderr)
    except (OSError, ValueError, RuntimeError, grpc.FutureTimeoutError) as exc:
        print(f"benchmark: {str(exc) or 'coordenador não ficou disponível no prazo'}",
              file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
