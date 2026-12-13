"""Streaming: Pub/Sub (POS events) -> validate -> BigQuery retail_raw.pos_events; bad rows -> dead-letter table.

Run:
python ingestion/dataflow_pos_stream.py --runner=DataflowRunner --project=$PROJECT --region=us-central1 \
  --temp_location=gs://$BUCKET/tmp --streaming --subscription=projects/$PROJECT/subscriptions/pos-events-sub
"""
import json
import logging
from datetime import datetime, timezone

import apache_beam as beam
from apache_beam.options.pipeline_options import PipelineOptions, StandardOptions


class Opts(PipelineOptions):
    @classmethod
    def _add_argparse_args(cls, p):
        p.add_argument("--subscription", required=True)


REQUIRED = ("event_id", "store_id", "event_ts", "gross_amount")


class ParseEvent(beam.DoFn):
    DEAD = "dead"

    def process(self, msg: bytes):
        try:
            e = json.loads(msg.decode("utf-8"))
            missing = [k for k in REQUIRED if k not in e]
            if missing:
                raise ValueError(f"missing {missing}")
            yield {
                "event_id": str(e["event_id"]),
                "store_id": str(e["store_id"]),
                "event_ts": e["event_ts"],
                "gross_amount": float(e["gross_amount"]),
                "return_amount": float(e.get("return_amount", 0)),
                "discount_amount": float(e.get("discount_amount", 0)),
                "cogs_amount": float(e.get("cogs_amount", 0)),
                "ingested_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as ex:  # noqa: BLE001
            logging.warning("bad POS event: %s", ex)
            yield beam.pvalue.TaggedOutput(self.DEAD, {
                "raw": msg.decode("utf-8", "replace"), "error": str(ex),
                "ingested_at": datetime.now(timezone.utc).isoformat()})


def run():
    opts = PipelineOptions()
    opts.view_as(StandardOptions).streaming = True
    o = opts.view_as(Opts)
    project = opts.get_all_options()["project"]
    with beam.Pipeline(options=opts) as p:
        out = (p
               | "Read" >> beam.io.ReadFromPubSub(subscription=o.subscription)
               | "Parse" >> beam.ParDo(ParseEvent()).with_outputs(ParseEvent.DEAD, main="ok"))
        out.ok | "ToBQ" >> beam.io.WriteToBigQuery(
            f"{project}:retail_raw.pos_events",
            create_disposition=beam.io.BigQueryDisposition.CREATE_NEVER,
            write_disposition=beam.io.BigQueryDisposition.WRITE_APPEND)
        out.dead | "DeadLetter" >> beam.io.WriteToBigQuery(
            f"{project}:retail_raw.pos_dead_letter",
            schema="raw:STRING,error:STRING,ingested_at:TIMESTAMP",
            write_disposition=beam.io.BigQueryDisposition.WRITE_APPEND)


if __name__ == "__main__":
    logging.getLogger().setLevel(logging.INFO)
    run()
