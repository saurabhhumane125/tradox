"use client";
import { useParams } from "next/navigation";
import type { SourceCandle } from "@/lib/chartData";
import { useQuery } from "@tanstack/react-query";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import { usePrediction } from "@/hooks/usePrediction";
import dynamic from "next/dynamic";
import PredictionPanel from "@/components/prediction/PredictionPanel";
import MultiHorizonCard from "@/components/prediction/MultiHorizonCard";
import PageHeader from "@/components/ui/PageHeader";
import PriceTick from "@/components/ui/PriceTick";
import { ArrowLeft } from "lucide-react";
import RefreshButton from "@/components/ui/RefreshButton";
import Link from "next/link";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useTradingStore } from "@/store/tradingStore";

const CandleChart = dynamic(() => import("@/components/charts/CandleChart"), {
  ssr: false,
  loading: () => <div className="panel-state" style={{ height: 420 }}>Loading chart...</div>,
});

type TradeMode = "intraday" | "swing";

const INTRADAY_TFS = ["1minute", "5minute", "15minute", "30minute"] as const;
const SWING_TFS = ["day"] as const;

function isIntradayTf(tf: string): tf is (typeof INTRADAY_TFS)[number] {
  return (INTRADAY_TFS as readonly string[]).includes(tf);
}

function pickHeaderPrice(prediction: {
  display_price?: unknown;
  current_price?: unknown;
} | null | undefined): number | null {
  if (!prediction) return null;
  const d = prediction.display_price;
  const c = prediction.current_price;
  if (typeof d === "number" && Number.isFinite(d)) return d;
  if (typeof c === "number" && Number.isFinite(c)) return c;
  if (typeof d === "string" && d !== "" && Number.isFinite(Number(d))) return Number(d);
  if (typeof c === "string" && c !== "" && Number.isFinite(Number(c))) return Number(c);
  return null;
}

export default function StockPage() {
  const { symbol } = useParams<{ symbol: string }>();
  const [mode, setMode] = useState<TradeMode>("swing");
  const [tf, setTf] = useState<string>("day");
  const setSelectedSymbol = useTradingStore(store => store.setSelectedSymbol);
  const setSelectedTimeframe = useTradingStore(store => store.setSelectedTimeframe);
  useEffect(() => { setSelectedSymbol(symbol); setSelectedTimeframe(tf); }, [symbol, tf, setSelectedSymbol, setSelectedTimeframe]);

  const tfOptions = useMemo(
    () => (mode === "intraday" ? [...INTRADAY_TFS] : [...SWING_TFS]),
    [mode]
  );

  const selectMode = (m: TradeMode) => {
    setMode(m);
    if (m === "swing") {
      setTf("day");
    } else if (!isIntradayTf(tf)) {
      setTf("5minute");
    }
  };

  const { data: prediction, isLoading: predLoading, isError: predError, isFetching: predictionFetching, refetch } = usePrediction(
    symbol,
    tf
  );

  const historyDays =
    tf === "day" ? 365 : tf === "30minute" ? 30 : tf === "15minute" ? 20 : 10;

  const { data: history, isError: historyError } = useQuery({
    queryKey: ["history", symbol, tf],
    queryFn: async () =>
      (await api.get(endpoints.history(symbol, tf, historyDays))).data,
    staleTime: 30000,
    refetchInterval: 30000,
  });

  const session = useQuery<{
    candles: SourceCandle[]; last_price: number | null; session_date: string; broker_symbol: string;
    retrieved_at: string; candles_retrieved_at: string | null; errors: string[];
  }>({
    queryKey: ["market-session", symbol, tf],
    queryFn: async () => (await api.get(endpoints.session(symbol, tf))).data,
    refetchInterval: 15000,
    staleTime: 10000,
    retry: 1,
  });

  const { data: newsData, isLoading: newsLoading, isError: newsError } = useQuery({
    queryKey: ["stock-news", symbol],
    queryFn: async () => (await api.get(endpoints.news(symbol, 48))).data,
    refetchInterval: 60000,
  });

  const { data: indicatorData } = useQuery<{ indicators?: { atr?: number } }>({
    queryKey: ["indicators", symbol, tf],
    queryFn: async () => (await api.get(endpoints.indicators(symbol, tf))).data,
    staleTime: 30000,
  });

  const candles = useMemo(() => [...(history?.candles ?? []), ...(session.data?.candles ?? [])], [history, session.data]);
  const signal = prediction?.signal ?? "HOLD";
  const sessionQuoteFresh = session.data?.last_price != null && !session.isError && Date.now() - Date.parse(session.data.retrieved_at) < 45000;
  const headerPrice = sessionQuoteFresh ? session.data?.last_price : pickHeaderPrice(prediction);
  const priceSource =
    sessionQuoteFresh ? "REST LTP" : typeof prediction?.price_source === "string" && prediction.price_source
      ? prediction.price_source
      : "EOD";

  const titleNode: ReactNode = (
    <span style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
      <Link href="/" className="btn-ghost" aria-label="Back to overview" style={{ padding: "4px 8px" }}><ArrowLeft size={14} /></Link>
      <span style={{ fontFamily: "JetBrains Mono, monospace" }}>{symbol}</span>
      {headerPrice != null && (
        <span
          style={{
            fontSize: 16,
            fontFamily: "JetBrains Mono, monospace",
            color: "#E0E6ED",
          }}
        >
          ₹<PriceTick symbol={symbol} fallback={headerPrice} fallbackSource={priceSource === "LTP" ? "REST LTP" : priceSource} />
        </span>
      )}
      {prediction != null && (
        <span
          title={
            priceSource.includes("LTP")
              ? "Upstox REST last traded price / session polling every 15 seconds"
              : "Last EOD close from features / daily candles"
          }
          style={{
            fontSize: 10,
            fontWeight: 700,
            padding: "2px 6px",
            borderRadius: 0,
            border: "1px solid #161C24",
            letterSpacing: "0.04em",
            color: priceSource.includes("LTP") ? "#00E676" : "#8A99A8",
            background: priceSource.includes("LTP") ? "#00E67612" : "transparent",
          }}
        >
          {priceSource}
        </span>
      )}
      {signal === "BUY" && <span className="signal-buy">BUY</span>}
      {signal === "SELL" && <span className="signal-sell">SELL</span>}
      {prediction && signal === "HOLD" && <span className="signal-hold">HOLD</span>}
    </span>
  );

  return (
    <>
      <PageHeader
        title={titleNode}
        subtitle={`NSE · ${mode.toUpperCase()} · ${prediction?.regime ?? "—"} · Risk: ${prediction?.risk_level ?? "—"}`}
        actions={
          <RefreshButton fetching={predictionFetching || session.isFetching} onRefresh={() => { void refetch(); void session.refetch(); }} />
        }
      />

      <div className="toolbar">
        {(["swing", "intraday"] as TradeMode[]).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => selectMode(m)}
            aria-pressed={mode === m}
          >
            {m === "swing" ? "Swing" : "Intraday"}
          </button>
        ))}
        <span style={{ fontSize: 11, color: "#8A99A8", marginLeft: 8 }}>
          {mode === "swing"
            ? "Daily chart · day model · multi-horizon T+1…T+30"
            : "Intraday candles · TF prediction"}
        </span>
      </div>

      <div className="toolbar mono">
        {tfOptions.map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTf(t)}
            aria-pressed={tf === t}
          >
            {t === "day" ? "1D" : t.replace("minute", "m")}
          </button>
        ))}
      </div>

      <div className="desk-grid">
        <div className="desk-stack">
          <div className="card" style={{ overflow: "hidden" }}>
            <div
              style={{
                padding: "12px 18px",
                borderBottom: "1px solid #161C24",
                fontSize: 13,
                fontWeight: 600,
                color: "#E0E6ED",
              }}
            >
              Price Chart ·{" "}
              {mode === "swing"
                ? "Swing (1D)"
                : `Intraday (${tf.replace("minute", "m")})`}
              <div className="muted" style={{ fontSize: 10, fontWeight: 400, marginTop: 6 }}>
                {session.isError ? "Session feed unavailable / showing stored history" : session.data?.errors.length ? session.data.errors.join(" / ") : session.data?.candles.length ? `Broker ${session.data.broker_symbol} / session ${session.data.session_date} / refresh 15s / latest bar may be forming` : "Waiting for current-session broker candles"}
                {session.data?.candles_retrieved_at && ` / received ${new Date(session.data.candles_retrieved_at).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })} IST`}
              </div>
            </div>
            <div style={{ minHeight: 420 }}>
              {candles.length > 0 ? (
                <CandleChart candles={candles} timeframe={tf} prediction={prediction} symbol={symbol} atr={indicatorData?.indicators?.atr} />
              ) : (
                <div
                  style={{
                    height: "100%",
                    minHeight: 420,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    color: "#8A99A8",
                    fontSize: 13,
                  }}
                >
                  {historyError ? "History unavailable" : "Loading chart..."}
                </div>
              )}
            </div>
          </div>

          {mode === "swing" && <MultiHorizonCard symbol={symbol} />}

          <div className="card" style={{ overflow: "hidden" }}>
            <div
              style={{
                padding: "12px 18px",
                borderBottom: "1px solid #161C24",
                fontSize: 13,
                fontWeight: 600,
                color: "#E0E6ED",
              }}
            >
              News · {symbol}
            </div>
            <div style={{ maxHeight: 260, overflowY: "auto" }}>
              {newsData?.items?.length ? (
                newsData.items.map(
                  (
                    item: {
                      title?: string;
                      source?: string;
                      verified?: boolean;
                      sentiment_score?: number;
                    },
                    i: number
                  ) => (
                    <div
                      key={i}
                      style={{ padding: "10px 18px", borderBottom: "1px solid #161C24" }}
                    >
                      <p
                        style={{
                          fontSize: 12,
                          color: "#E0E6ED",
                          marginBottom: 6,
                          lineHeight: 1.5,
                        }}
                      >
                        {item.title}
                      </p>
                      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <span className="tag">{item.source}</span>
                        {item.verified && (
                          <span style={{ fontSize: 10, color: "#00E676" }}>✓</span>
                        )}
                        <span
                          style={{
                            fontSize: 10,
                            marginLeft: "auto",
                            color:
                              typeof item.sentiment_score !== "number" || !Number.isFinite(item.sentiment_score) ? "var(--muted)" : item.sentiment_score > 0.1
                                ? "#00E676"
                                : (item.sentiment_score ?? 0) < -0.1
                                ? "#FF1744"
                                : "#FFC107",
                          }}
                        >
                          {fmt.sentiment(item.sentiment_score)}
                        </span>
                      </div>
                    </div>
                  )
                )
              ) : (
                <div
                  style={{
                    padding: 24,
                    color: "#8A99A8",
                    fontSize: 12,
                    textAlign: "center",
                  }}
                >
                  {newsLoading ? "Loading news…" : newsError ? "News unavailable" : `No news for ${symbol}`}
                </div>
              )}
            </div>
          </div>
        </div>

        <div style={{ minWidth: 0 }}>
          {predLoading ? (
            <section className="panel" aria-busy="true" aria-label="Loading decision support"><div className="panel-header">Decision support <span className="muted">Loading</span></div><div className="prediction-skeleton"><div className="skeleton-heading" />{[0, 1, 2, 3, 4, 5].map(row => <div className="skeleton-row" key={row}><span /><span /></div>)}<p className="muted">Loading model analysis…</p></div></section>
          ) : prediction ? (
            <PredictionPanel prediction={prediction} />
          ) : (
            <div
              className="card"
              style={{ padding: 24, textAlign: "center", color: "#8A99A8", fontSize: 13 }}
            >
              {predError ? "Prediction unavailable. Retry with Refresh." : "No prediction"}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
