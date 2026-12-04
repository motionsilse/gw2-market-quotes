"""Measure a normal cold visit. Keep the first 24 hours of observations in Git."""
import json
import math
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

UTC = timezone.utc
MARKET = "https://trade.guildwar.win/"
DIR = Path("pilot")


def stamp():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def elapsed(a, b):
    return round((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds(), 2)


def probe(stats):
    endpoint = "http://127.0.0.1:9515"

    def call(url, body=None):
        req = Request(endpoint + url, data=None if body is None else json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=35) as response:
            return json.load(response)["value"]

    driver = subprocess.Popen(["chromedriver", "--port=9515"], stdout=subprocess.DEVNULL)
    try:
        for _ in range(40):
            try:
                if call("/status")["ready"]:
                    break
            except OSError:
                time.sleep(.25)
        caps = {"browserName": "chrome", "pageLoadStrategy": "eager",
                "goog:loggingPrefs": {"performance": "ALL"},
                "goog:chromeOptions": {"binary": shutil.which("google-chrome"),
                                      "args": ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage"]}}
        session = call("/session", {"capabilities": {"alwaysMatch": caps}})["sessionId"]
        path = "/session/" + session
        prices = json.loads(Path("public/quotes.json").read_bytes())
        started = stamp()
        deadline = time.monotonic() + 105
        # Include all feed requests made by this probe, including stale revision retries.
        feed_ids, transfers = set(), {}
        checked_rows = 0
        while time.monotonic() < deadline:
            call(path + "/url", {"url": MARKET})
            for _ in range(12):
                result = call(path + "/execute/sync", {"script": """
                  const hash = document.querySelector('#market-time')?.dataset.quoteHash;
                  const rows = [...document.querySelectorAll('#market-rows tr')].slice(0,3).map(row=>{
                    const cells = [...row.cells].slice(1);
                    const value = cell => [...cell.querySelectorAll('.market-coin')].reduce((sum, el) => {
                      const unit = el.querySelector('img').src.split('/').pop().split('.')[0];
                      return sum + Number(el.firstChild.textContent.replace(/,/g,''))*({gold:10000,silver:100,copper:1}[unit]);
                    }, 0);
                    return [row.querySelector('button').dataset.itemId,
                      ...[cells[1],cells[0]].map(value),
                      ...[cells[1],cells[0]].map(c=>Number(c.querySelector('.market-volume').textContent.replace(/,/g,'')))];
                  });
                  return {hash, rows};
                """, "args": []})
                if result.get("hash") == stats["sha256"] and result["rows"] and all(
                    prices.get(id_) == values for id_, *values in result["rows"]):
                    checked_rows = len(result["rows"])
                    break
                time.sleep(1)
            for item in call(path + "/log", {"type": "performance"}):
                msg = json.loads(item["message"])["message"]
                p = msg.get("params", {})
                if msg["method"] == "Network.responseReceived" and "/gw2-market-quotes/" in p["response"]["url"]:
                    feed_ids.add(p["requestId"])
                if msg["method"] == "Network.loadingFinished":
                    transfers[p["requestId"]] = int(p["encodedDataLength"])
            if checked_rows:
                break
            time.sleep(7)
        end = stamp()
        return {"status": "visible" if checked_rows else "not-visible-within-probe",
                "probeStarted": started, "checkedAt": end, "checkedRows": checked_rows,
                "feedTransferBytes": sum(transfers.get(key, 0) for key in feed_ids),
                "lagSeconds": elapsed(stats["at"], end) if checked_rows else None}
    finally:
        driver.terminate()
        driver.wait(timeout=10)


def report(records, first, finished):
    samples = [r for r in records if r["time"] >= first] if first else []
    shown = [r for r in samples if r["status"] == "visible"]

    def quantiles(values):
        vals = sorted(values)
        if not vals:
            return "—"
        return " / ".join(f"{vals[math.ceil(q * len(vals)) - 1]:,.1f}" for q in (.5, .95, 1))

    def total(key):
        return f"{sum(r.get(key, 0) for r in samples):,}"

    times = sorted(r["at"] for r in samples if "at" in r)
    gaps = [elapsed(a, b)/60 for a, b in zip(times, times[1:])]
    def korea(value):
        return datetime.fromisoformat(value).astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S")

    end = (datetime.fromisoformat(first) + timedelta(days=1)).isoformat() if first else None
    scheduled = sum(r.get("trigger") == "schedule" for r in samples)
    status = f"측정 종료 · 24시간 예약 실행 {scheduled}회 / 목표 96회" if finished else ("측정 중" if first else "첫 화면 확인 대기")
    lines = ["# 거래소 가격 24시간 실측", "", status, "",
             f"측정 기간(한국시간) · {korea(first)+' ~ '+korea(end) if first else '—'}", "",
             f"최근 표본(한국시간) · {korea(records[-1]['time'])}", "",
             "| 측정 항목 | 결과 |", "|---|---:|",
             f"| 실제 실행 / 가격 표시 확인 | {len(samples)} / {len(shown)} |",
             f"| 예약 실행 / 수동 실행 | {sum(r.get('trigger')=='schedule' for r in samples)} / {sum(r.get('trigger')=='workflow_dispatch' for r in samples)} |",
             f"| 수집 간격 중앙값 / 95백분위 / 최대 (분) | {quantiles(gaps)} |",
             f"| 수집 완료 → Chrome 가격 일치 중앙값 / 95백분위 / 최대 (초) | {quantiles([r['lagSeconds'] for r in shown])} |",
             f"| GW2 API 요청 / 재시도 | {total('requests')} / {total('retries')} |",
             f"| 성공한 API 응답 본문 합계 (바이트) | {total('apiBodyBytes')} |",
             f"| Pages 배포용 압축 아티팩트 합계 (측정 {sum('artifactBytes' in r for r in samples)}건, 바이트) | {total('artifactBytes')} |",
             f"| Chrome 시세 파일 전송 합계 (바이트) | {total('feedTransferBytes')} |",
             f"| 시세가 표시된 시험 방문당 전송량 중앙값 (바이트) | {quantiles([r['feedTransferBytes'] for r in shown]).split(' / ')[0]} |",
             "", "GitHub 실행기의 새 Chrome에서 운영 한국어 페이지의 최대 세 아이템의 매수·매도 가격과 양쪽 수량을 대조합니다. 표시 지연은 수집을 끝낸 뒤 실제 값의 일치를 관찰한 시점까지입니다. 게임 내 주문 시각과 전체 방문자 트래픽은 관측 대상에 포함되지 않습니다.",
             "예약이 밀리거나 누락될 수 있습니다. 15분 주기의 하루 목표는 96회입니다. API 바이트는 수집이 완료된 회차의 성공한 응답 본문, 브라우저 바이트는 시험 방문에서 Chrome이 기록한 시세 요청 전송량입니다."]
    return "\n".join(lines) + "\n"


def main():
    DIR.mkdir(exist_ok=True)
    db = DIR / "samples.json"
    history = json.loads(db.read_bytes()) if db.exists() else []
    first = next((r["time"] for r in history if r["status"] == "visible"), None)
    cutoff = datetime.fromisoformat(first) + timedelta(days=1) if first else None
    if cutoff and datetime.now(UTC) >= cutoff:
        (DIR / "README.md").write_text(report(history, first, True), encoding="utf-8")
        return
    record = {"time": stamp(), "run": os.environ["GITHUB_RUN_ID"], "trigger": os.environ["GITHUB_EVENT_NAME"],
              "status": "deploy-" + os.environ["DEPLOYED"]}
    if Path("collection.json").exists():
        stats = json.loads(Path("collection.json").read_bytes())
        record.update(stats)
        if os.environ["DEPLOYED"] == "success":
            try:
                record.update(probe(stats))
            except Exception as error:
                record.update(status="probe-error", error=str(error)[:250])
                print("Probe failed:", error, flush=True)
    try:
        url = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{record['run']}/artifacts"
        artifacts = json.loads(subprocess.check_output(["gh", "api", url]))["artifacts"]
        record["artifactBytes"] = next(a["size_in_bytes"] for a in artifacts if a["name"] == "github-pages")
    except (StopIteration, subprocess.CalledProcessError):
        pass
    history = [r for r in history if r["run"] != record["run"]] + [record]
    db.write_text(json.dumps(history, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    first = first or (record["time"] if record["status"] == "visible" else None)
    (DIR / "README.md").write_text(report(history, first, False), encoding="utf-8")
    print(record)


if __name__ == "__main__":
    main()
