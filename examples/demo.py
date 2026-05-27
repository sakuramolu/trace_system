import random
import time

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sdk.trace_logger import TraceLogger


def run_demo() -> None:
    logger = TraceLogger(
        base_url="http://127.0.0.1:9000",
        api_key="trace-live-8a764abc984bf226ca96cca12bb6a850",
        app="demo-service",
        env="dev",
        include_fields=["user_id", "order_id", "cost_ms", "error_type"],
        mask_fields=["token"],
        mask_patterns=[r"password", r"secret"],
        sample_rate=0.8,
        level_sample_rates={"ERROR": 1.0},
    )

    for i in range(20):
        with logger.span(
            "checkout",
            fields={"user_id": f"u-{i}", "order_id": f"o-{1000 + i}", "cost_ms": 0},
            indexed_fields={"order": f"o-{1000 + i}"},
        ) as ctx:
            cost = random.randint(20, 180)
            time.sleep(cost / 1000)
            logger.log(
                name="db.query",
                level="INFO",
                message="select order",
                trace_id=ctx["trace_id"],
                span_id=ctx["span_id"],
                fields={
                    "user_id": f"u-{i}",
                    "order_id": f"o-{1000 + i}",
                    "cost_ms": cost,
                },
                indexed_fields={"sql": "order"},
            )

            if i % 7 == 0:
                logger.log(
                    name="payment.gateway",
                    level="ERROR",
                    message="gateway timeout",
                    trace_id=ctx["trace_id"],
                    span_id=ctx["span_id"],
                    status="error",
                    fields={
                        "user_id": f"u-{i}",
                        "order_id": f"o-{1000 + i}",
                        "error_type": "Timeout",
                        "token": "demo-token-abc",
                    },
                    indexed_fields={"payment": "timeout"},
                )

    logger.close()


if __name__ == "__main__":
    run_demo()
