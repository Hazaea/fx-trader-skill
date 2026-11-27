---
name: fx-macro
description: Interpret central-bank decisions and political or economic policy events inside an FX or gold analysis. Use for Fed, ECB, BoE, BoJ, rate surprises, tariffs and event repricing. Arabic examples include حلل قرار الفائدة، أثر تصريحات ترامب على الدولار، ولماذا تحرك اليورو بعد القرار.
---

# Monetary and economic policy in a market brief

Use this capability when policy can change the answer to the parent market question. A simple quote or technical level can use the pricing tools directly. For a pair, examine the change on both currency legs when relevant. For gold, investigate relevant dollar, real-yield and risk channels. Describe the economic mechanism as a hypothesis until supported by observations.

1. Search the appropriate official release archive: [Fed](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm), [ECB](https://www.ecb.europa.eu/press/govcdec/mopo/html/index.en.html), [BoE](https://www.bankofengland.co.uk/monetary-policy), [BoJ](https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm), or [White House](https://www.whitehouse.gov/presidential-actions/) for US executive actions. Track statements, press conferences, minutes and later revisions by their own publication times. Cite the actual release and compare it with the previous release on the same measure. Select inflation, employment, wages or growth evidence only when it bears on this thesis.
2. Locate a dated forecast, survey or pricing observation available before the decision. Preserve its type and its numerical precision. For a range, explicitly use the same lower bound, upper bound or midpoint across actual, prior and expectation. Record conservative availability times when only a date is known. The demo uses midnight UTC the following day for the June 4 ING preview. A projection from an earlier day is a dated baseline and may differ from pricing immediately before the release.
3. Prepare an event record following [the EUR/USD example](examples/ecb-2024-06-06.json). Store live work under the requesting workspace's fx_trader directory. Use a publication timestamp with offset. For a political event use kind `policy_action`, issuer, instrument and scheduled_at, plus a release containing available_at, stage (remark/proposal/signed/in_force/withdrawn), summary, source and optional effective_date. Verify provenance from the original channel. Attach public views returned by fx-sentiment as dated objects with available_at, source, thesis and horizon for the same idea. An absent social sample is unknown. An institutional preview is evidence of expectations, and should not also count as a crowd vote.
4. Run `python path/to/event.py --event PATH --as-of TIMESTAMP` from the user's workspace. The program computes a signed change in basis points and the difference versus the identifiable baseline. It accepts an optional FXCM minute file or a historical week for FX reactions. Without a verified price window, report the decision and the missing observation. For spot gold obtain matching sourced XAU/USD prices separately and report the change in USD/oz. A political event with day-only timing is unsuitable for minute-level reaction measurement.
5. Return one answer to the original question in the user's language. Tie the event, any surprise, observed repricing and competing interpretation to the existing idea. State the next observable condition for confirming or dropping the idea. Price movement in an event window alone does not identify the cause. If several releases overlap, attribute the window to the cluster unless independent evidence resolves attribution.

## Reproduce the historical example

For a political release, see [the April 2 US tariff order](examples/us-tariffs-2025-04-02.json). Omit scheduled_at for an unscheduled event. This example conservatively makes the record available after the publication day ended in Washington. Set release.time_precision to `minute` only when the minute of release can be verified. Otherwise the engine reports `release_minute_unverified`.

From the repository root, using Python 3.9+ and the standard library. The optional remote archive fetch uses curl on PATH.

```sh
python skills/fx-macro/event.py --demo --as-of 2024-06-06T12:14:00Z
python skills/fx-macro/event.py --demo --as-of 2024-06-06T12:15:00Z
python skills/fx-macro/event.py --demo --as-of 2024-06-06T12:20:00Z --fxcm-week 2024/23
```

The last command requests [FXCM's indicative UTC minute bars](https://github.com/fxcm/MarketData#candledata). Alternatively, save the provider's gzip file as EURUSD-2024-W23.csv.gz and use `--bars EURUSD-2024-W23.csv.gz`. The baseline is the closing bid/ask midpoint of the minute immediately before the announcement. The end price is the closing midpoint of the final minute in the requested window. A missing minute invalidates that window. The resulting change in pips describes the quoted market and excludes transaction costs.
