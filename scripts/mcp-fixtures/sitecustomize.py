"""Local transport doubles for the network-isolated patent server."""
import json

import httpx
from google.cloud import bigquery


class EstimateClient:
    def __init__(self, **kwargs):
        assert kwargs["project"] == "synthetic"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def query(self, sql, job_config, timeout):
        assert job_config.dry_run and job_config.query_parameters
        assert "SELECT" in sql.upper()
        return type("Estimate", (), {"total_bytes_processed": 12345})()


def response(request):
    assert request.headers.get("X-API-KEY") == "fixture-only"
    assert request.url.host == "api.uspto.gov"
    fields = json.loads(request.content) if request.content else dict(request.url.params)
    return httpx.Response(200, json={
        "count": 1,
        "fixturePath": request.url.path,
        "fixtureVerb": request.method,
        "fixtureQuery": fields.get("q"),
        "fixtureLimit": fields.get("pagination", fields).get("limit"),
    })


class FixtureClient(httpx.AsyncClient):
    def __init__(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(response)
        super().__init__(*args, **kwargs)


bigquery.Client = EstimateClient
httpx.AsyncClient = FixtureClient
