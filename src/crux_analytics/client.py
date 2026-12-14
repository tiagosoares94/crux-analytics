"""Cliente da CrUX History API."""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date
from typing import Any

from crux_analytics.metrics import METRICS_BY_API_NAME
from crux_analytics.models import Period

HISTORY_ENDPOINT = "https://chromeuxreport.googleapis.com/v1/records:queryHistoryRecord"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class CruxError(Exception):
    """Falha ao consultar a CrUX API."""


class CruxNotFoundError(CruxError):
    """O CrUX não tem dados suficientes para a origin/form factor pedidos."""


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _to_date(raw: dict[str, int]) -> date:
    return date(raw["year"], raw["month"], raw["day"])


def parse_history(payload: dict[str, Any], origin: str, form_factor: str) -> list[Period]:
    """Converte a resposta da History API em uma lista de :class:`Period`.

    Args:
        payload: JSON retornado por ``records:queryHistoryRecord``.
        origin: Origin consultada.
        form_factor: Form factor consultado (``ALL`` quando omitido na requisição).

    Returns:
        Um :class:`Period` por métrica conhecida e por período de coleta.
    """
    record = payload.get("record", {})
    periods_raw = record.get("collectionPeriods", [])
    windows = [(_to_date(p["firstDate"]), _to_date(p["lastDate"])) for p in periods_raw]
    result: list[Period] = []

    for api_name, data in record.get("metrics", {}).items():
        metric = METRICS_BY_API_NAME.get(api_name)
        if metric is None:
            continue
        p75s = data.get("percentilesTimeseries", {}).get("p75s", [])
        bins = data.get("histogramTimeseries", [])
        for i, (first, last) in enumerate(windows):
            shares = [
                _to_float(b.get("densities", [])[i]) if i < len(b.get("densities", [])) else None
                for b in bins[:3]
            ]
            shares += [None] * (3 - len(shares))
            result.append(
                Period(
                    origin=origin,
                    form_factor=form_factor,
                    metric=metric.key,
                    first_date=first,
                    last_date=last,
                    p75=_to_float(p75s[i]) if i < len(p75s) else None,
                    good=shares[0],
                    ni=shares[1],
                    poor=shares[2],
                )
            )
    return result


def fetch_history(
    origin: str,
    form_factor: str,
    api_key: str,
    period_count: int = 40,
    *,
    kind: str = "origin",
    timeout: float = 30.0,
    max_retries: int = 3,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Period]:
    """Busca o histórico semanal de uma origin (ou URL) na CrUX History API.

    Args:
        origin: Origin ou URL a consultar.
        form_factor: ``PHONE``, ``DESKTOP``, ``TABLET`` ou ``ALL``.
        api_key: Chave da API do Google Cloud com a CrUX API habilitada.
        period_count: Quantos períodos semanais pedir (1–40).
        kind: ``"origin"`` para o site inteiro ou ``"url"`` para uma página.
        timeout: Timeout de cada requisição, em segundos.
        max_retries: Tentativas extras para erros transitórios (429/5xx).
        opener: Injeção de dependência para testes.
        sleep: Injeção de dependência para testes.

    Raises:
        CruxNotFoundError: Se não houver dados para a combinação pedida.
        CruxError: Para qualquer outra falha.
    """
    if kind not in ("origin", "url"):
        raise ValueError(f"kind inválido: {kind}")
    body: dict[str, Any] = {kind: origin, "collectionPeriodCount": period_count}
    if form_factor != "ALL":
        body["formFactor"] = form_factor
    request = urllib.request.Request(
        f"{HISTORY_ENDPOINT}?key={api_key}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    for attempt in range(max_retries + 1):
        try:
            with opener(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return parse_history(payload, origin, form_factor)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise CruxNotFoundError(
                    f"Sem dados no CrUX para {origin} ({form_factor})."
                ) from exc
            if exc.code in RETRYABLE_STATUS and attempt < max_retries:
                sleep(2**attempt)
                continue
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise CruxError(f"HTTP {exc.code} ao consultar {origin}: {detail}") from exc
        except urllib.error.URLError as exc:
            if attempt < max_retries:
                sleep(2**attempt)
                continue
            raise CruxError(f"Falha de rede ao consultar {origin}: {exc.reason}") from exc
    raise CruxError("Número máximo de tentativas excedido.")  # pragma: no cover
