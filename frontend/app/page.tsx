import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  BellRing,
  BrainCircuit,
  CircleDot,
  Clock3,
  FlaskConical,
  GitBranch,
  MapPin,
  Radio,
  ShieldCheck,
  Sparkles,
  Split,
  TrainFront,
  TriangleAlert,
} from "lucide-react";
import { buttonClass } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const RISK_STATES = [
  {
    label: "Safe",
    copy: "Enough buffer remains after the walk and boarding cutoff.",
    className: "border-signal-200 bg-signal-50 text-signal-700",
    dot: "bg-signal-500",
  },
  {
    label: "Caution",
    copy: "Still catchable, but only just. One more delay breaks the plan.",
    className: "border-[#f0d69b] bg-amber-mist text-amber-ink",
    dot: "bg-[#c58a12]",
  },
  {
    label: "High risk",
    copy: "A small additional delay would likely miss the onward train.",
    className: "border-[#f5c9b5] bg-[#fdeee6] text-[#a33d16]",
    dot: "bg-[#d9602c]",
  },
  {
    label: "Missed",
    copy: "Estimated arrival is after the onward train's boarding cutoff.",
    className: "border-[#f4bfcd] bg-[#fdeaef] text-[#a11d3c]",
    dot: "bg-[#c82d52]",
  },
  {
    label: "Unverified",
    copy: "Missing or stale data. Fog Mode refuses to guess.",
    className: "border-ink-900/15 bg-mist-100 text-ink-600",
    dot: "bg-ink-400",
  },
];

const SCENARIOS = [
  { id: "A", label: "Safe", delay: "0 min", copy: "Ample buffer", tone: "safe" },
  { id: "B", label: "Caution", delay: "45 min", copy: "Tight transfer", tone: "caution" },
  { id: "C", label: "High risk", delay: "75 min", copy: "Alternative needed", tone: "risk" },
  { id: "D", label: "Missed", delay: "95 min", copy: "Cutoff passed", tone: "missed" },
];

export default function LandingPage() {
  return (
    <div className="relative min-h-screen overflow-hidden bg-mist-50">
      <div className="fog-layer pointer-events-none absolute inset-x-0 top-0 h-[720px] opacity-80" />
      <div className="grid-paper pointer-events-none absolute inset-x-0 top-0 h-[720px]" />

      <header className="relative z-20 mx-auto flex max-w-6xl items-center justify-between px-5 py-5 sm:px-8">
        <Link href="/" className="flex shrink-0 items-center gap-2.5">
          <span className="relative flex h-9 w-9 items-center justify-center overflow-hidden rounded-[11px] bg-ink-900">
            <span className="absolute inset-x-0 top-2.5 h-[1.5px] rounded-full bg-signal-300/80" />
            <span className="absolute inset-x-1 top-[17px] h-[1.5px] rounded-full bg-signal-300/50" />
            <span className="absolute inset-x-2 top-[22px] h-[1.5px] rounded-full bg-signal-300/25" />
            <span className="absolute bottom-1.5 right-1.5 h-1 w-1 rounded-full bg-signal-400" />
          </span>
          <div>
            <p className="text-[16px] font-semibold leading-none tracking-[-0.04em] text-ink-900">
              Fog Mode
            </p>
            <p className="mt-1 hidden font-mono text-[9px] uppercase tracking-[0.18em] text-ink-400 sm:block">
              connection intelligence
            </p>
          </div>
        </Link>
        <nav className="hidden items-center gap-7 text-[13px] font-medium text-ink-500 sm:flex">
          <a href="#how" className="transition-colors hover:text-ink-900">
            How it works
          </a>
          <a href="#states" className="transition-colors hover:text-ink-900">
            Risk states
          </a>
          <a href="#trust" className="transition-colors hover:text-ink-900">
            Data integrity
          </a>
          <a href="#demo" className="transition-colors hover:text-ink-900">
            Demo
          </a>
        </nav>
        <Link
          href="/dashboard"
          className={buttonClass("primary", "sm", "shrink-0 whitespace-nowrap")}
        >
          <span className="lg:hidden">Dashboard</span>
          <span className="hidden lg:inline">Open dashboard</span>
          <ArrowUpRight className="h-3.5 w-3.5" />
        </Link>
      </header>

      <main className="relative z-10">
        {/* Hero */}
        <section className="mx-auto grid max-w-6xl items-center gap-14 px-5 pb-20 pt-12 sm:px-8 lg:grid-cols-[1.05fr_0.95fr] lg:pb-28 lg:pt-20">
          <div className="animate-rise">
            <div className="inline-flex items-center gap-2 rounded-full border border-ink-900/10 bg-white/70 py-1 pl-1 pr-3 backdrop-blur">
              <span className="rounded-full bg-ink-900 px-2.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-white">
                Fog Mode 01
              </span>
              <span className="text-[11px] font-medium text-ink-500">
                Train connection risk, explained
              </span>
            </div>
            <h1 className="mt-6 text-balance font-display text-[clamp(3.2rem,7.5vw,5.8rem)] leading-[0.92] tracking-[-0.035em] text-ink-950">
              Know before
              <br />
              the fog <em className="text-signal-600">settles.</em>
            </h1>
            <p className="mt-6 max-w-xl text-[15px] leading-relaxed text-ink-500 sm:text-base">
              Your train is running late. Your connection leaves in forty minutes. Fog Mode
              calculates whether you can still make it, explains exactly why, and finds a
              feasible onward service — before you reach the platform.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link href="/dashboard" className={buttonClass("primary", "lg")}>
                See the live demo <ArrowRight className="h-4 w-4" />
              </Link>
              <Link href="/demo" className={buttonClass("secondary", "lg")}>
                <FlaskConical className="h-4 w-4" /> Run a scenario
              </Link>
            </div>
            <p className="mt-4 flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-ink-400">
              <ShieldCheck className="h-3.5 w-3.5" />
              Local-first · no live rail credentials · simulated data labelled everywhere
            </p>
          </div>

          {/* Hero visual */}
          <div className="relative animate-rise [animation-delay:120ms]">
            <div className="absolute -left-10 top-16 h-56 w-56 rounded-full bg-signal-300/25 blur-3xl" />
            <div className="relative rounded-[1.75rem] border border-ink-900/10 bg-white/90 p-2 shadow-[0_50px_100px_-60px_rgba(6,21,18,0.65)] backdrop-blur">
              <div className="rounded-[1.4rem] bg-mist-50 p-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-mono text-[9px] uppercase tracking-[0.18em] text-ink-400">
                      Connection analysis
                    </p>
                    <p className="mt-1 text-sm font-semibold tracking-[-0.02em] text-ink-900">
                      Bengaluru → Vijayawada
                    </p>
                  </div>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-[#f5c9b5] bg-[#fdeee6] px-3 py-1 text-xs font-semibold text-[#a33d16]">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#d9602c]" /> High risk
                  </span>
                </div>

                <div className="mt-5 flex items-center gap-3 rounded-2xl border border-ink-900/[0.07] bg-white p-3.5">
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-mist-100 text-ink-600">
                    <TrainFront className="h-4 w-4" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-ink-800">FM1001 · Coastal Express</p>
                    <p className="font-mono text-[10px] text-ink-400">SBC → MAS · arrives 13:10</p>
                  </div>
                  <span className="ml-auto rounded-full bg-amber-mist px-2 py-0.5 font-mono text-[9px] font-semibold text-amber-ink">
                    +75
                  </span>
                </div>

                <div className="relative my-1 flex items-center gap-2 pl-[17px]">
                  <span className="h-5 w-px border-l border-dashed border-ink-300" />
                  <span className="rounded-full border border-ink-900/10 bg-white px-2 py-0.5 font-mono text-[9px] text-ink-500">
                    transfer at MAS · 8 min walk
                  </span>
                </div>

                <div className="flex items-center gap-3 rounded-2xl border border-ink-900/[0.07] bg-white p-3.5">
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-mist-100 text-ink-600">
                    <TrainFront className="h-4 w-4" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-ink-800">FM2001 · Coromandel Link</p>
                    <p className="font-mono text-[10px] text-ink-400">
                      MAS → BZA · departs 14:00
                    </p>
                  </div>
                  <span className="ml-auto rounded-full bg-mist-100 px-2 py-0.5 font-mono text-[9px] text-ink-500">
                    cutoff 10m
                  </span>
                </div>

                <div className="mt-4 grid grid-cols-3 gap-2">
                  {[
                    ["Arrive", "13:10"],
                    ["Depart", "14:00"],
                    ["Buffer", "−15m"],
                  ].map(([label, value], index) => (
                    <div
                      key={label}
                      className={`rounded-xl border border-ink-900/[0.06] px-2.5 py-2 ${
                        index === 2 ? "bg-[#fdeaef]" : "bg-white"
                      }`}
                    >
                      <p className="font-mono text-[8px] uppercase tracking-[0.14em] text-ink-400">
                        {label}
                      </p>
                      <p
                        className={`mt-0.5 font-mono text-sm font-semibold tabular-nums ${
                          index === 2 ? "text-[#a11d3c]" : "text-ink-900"
                        }`}
                      >
                        {value}
                      </p>
                    </div>
                  ))}
                </div>

                <div className="mt-4 rounded-xl border border-ink-900/[0.07] bg-white p-3">
                  <p className="flex items-center gap-1.5 font-mono text-[9px] font-semibold uppercase tracking-[0.14em] text-ink-400">
                    <GitBranch className="h-3 w-3 text-signal-600" /> Alternative found
                  </p>
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold text-ink-800">FM2005 · Delta Express</p>
                      <p className="font-mono text-[9px] text-ink-400">MAS 14:15 → BZA 22:40</p>
                    </div>
                    <span className="rounded-full border border-signal-200 bg-signal-50 px-2 py-0.5 font-mono text-[9px] font-semibold text-signal-700">
                      feasible
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="relative z-10 mt-4 ml-2 w-fit rounded-2xl border border-ink-900/10 bg-ink-950 p-3.5 text-white shadow-xl sm:ml-6">
              <div className="flex items-center gap-2">
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-signal-400 opacity-60" />
                  <span className="relative h-2 w-2 rounded-full bg-signal-400" />
                </span>
                <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-white/60">
                  Risk engine
                </p>
              </div>
              <p className="mt-1 font-mono text-lg font-semibold tabular-nums">
                −15<span className="ml-1 text-[10px] font-normal text-white/50">min buffer</span>
              </p>
              <p className="mt-0.5 text-[9px] text-white/40">deterministic · explainable</p>
            </div>
          </div>
        </section>

        {/* Problem strip */}
        <section className="border-y border-ink-900/[0.08] bg-white/55">
          <div className="mx-auto grid max-w-6xl gap-px px-5 py-10 sm:grid-cols-3 sm:px-8">
            {[
              {
                icon: Clock3,
                stat: "8 min",
                label: "Platform transfer",
                copy: "The walk is not zero, and neither is the boarding cutoff.",
              },
              {
                icon: Split,
                stat: "−15 min",
                label: "Remaining buffer",
                copy: "One arithmetic error turns a catch into a missed connection.",
              },
              {
                icon: BrainCircuit,
                stat: "5 states",
                label: "Explainable verdicts",
                copy: "No vague scores. Every result carries its evidence.",
              },
            ].map((item) => (
              <div key={item.label} className="px-2 py-2 sm:px-7">
                <item.icon className="h-4 w-4 text-signal-600" />
                <p className="mt-3 font-mono text-2xl font-semibold tracking-[-0.04em] text-ink-900">
                  {item.stat}
                </p>
                <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
                  {item.label}
                </p>
                <p className="mt-2 text-[13px] leading-relaxed text-ink-500">{item.copy}</p>
              </div>
            ))}
          </div>
        </section>

        {/* How it works */}
        <section id="how" className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <div className="max-w-2xl">
            <Badge tone="signal">The method</Badge>
            <h2 className="mt-4 text-balance font-display text-[clamp(2.2rem,4vw,3.4rem)] leading-[0.98] tracking-[-0.03em] text-ink-950">
              One clear answer.
              <br />
              Every step <em className="text-signal-600">shown.</em>
            </h2>
            <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
              Fog Mode subtracts the real cost of changing trains from the real time you have.
              The result is a buffer, a risk state, and a recommendation you can audit.
            </p>
          </div>

          <div className="mt-12 grid gap-4 lg:grid-cols-3">
            {[
              {
                step: "01",
                icon: Radio,
                title: "Read the running status",
                copy: "Scheduled arrival, estimated arrival, provider confidence and data freshness are captured together. Stale evidence is never silently trusted.",
              },
              {
                step: "02",
                icon: Split,
                title: "Subtract the real transfer",
                copy: "Available time minus boarding cutoff, minus the platform walk, minus your safety buffer. Missing transfer data becomes Unverified — never zero.",
              },
              {
                step: "03",
                icon: GitBranch,
                title: "Explain and recover",
                copy: "Get the verdict, the arithmetic, the reasons, a recommended action, and provider-sourced alternatives when the connection breaks.",
              },
            ].map((item) => (
              <div
                key={item.step}
                className="group rounded-[1.5rem] border border-ink-900/[0.08] bg-white/80 p-6 transition-all duration-300 hover:-translate-y-1 hover:border-signal-300 hover:shadow-[0_30px_70px_-50px_rgba(6,21,18,0.6)]"
              >
                <div className="flex items-center justify-between">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-mist-100 text-ink-600 transition-colors group-hover:bg-signal-50 group-hover:text-signal-700">
                    <item.icon className="h-[18px] w-[18px]" />
                  </span>
                  <span className="font-mono text-[10px] tracking-[0.16em] text-ink-300">
                    {item.step}
                  </span>
                </div>
                <h3 className="mt-5 text-[15px] font-semibold tracking-[-0.02em] text-ink-900">
                  {item.title}
                </h3>
                <p className="mt-2 text-[13px] leading-relaxed text-ink-500">{item.copy}</p>
              </div>
            ))}
          </div>

          <div className="mt-4 overflow-hidden rounded-[1.5rem] border border-ink-900/10 bg-ink-950 p-6 text-white sm:p-8">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-white/40">
                The formula
              </p>
              <span className="rounded-full border border-white/15 px-2.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-white/50">
                deterministic
              </span>
            </div>
            <div className="mt-5 flex flex-wrap items-center gap-x-3 gap-y-2 font-mono text-sm sm:text-base">
              <span className="text-signal-300">buffer</span>
              <span className="text-white/30">=</span>
              <span className="text-white/80">(departure − arrival − cutoff)</span>
              <span className="text-white/30">−</span>
              <span className="text-white/80">(transfer walk + safety buffer)</span>
            </div>
            <div className="mt-6 grid gap-4 border-t border-white/10 pt-5 text-[12px] text-white/50 sm:grid-cols-3">
              <p>
                <span className="text-white/80">Unknown input?</span> The result is Unverified.
              </p>
              <p>
                <span className="text-white/80">Stale status?</span> Confidence collapses to low.
              </p>
              <p>
                <span className="text-white/80">Every verdict?</span> Carries reasons and actions.
              </p>
            </div>
          </div>
        </section>

        {/* Risk states */}
        <section id="states" className="border-y border-ink-900/[0.08] bg-white/60">
          <div className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
            <div className="flex flex-wrap items-end justify-between gap-6">
              <div className="max-w-xl">
                <Badge tone="outline">Risk states</Badge>
                <h2 className="mt-4 font-display text-[clamp(2.2rem,4vw,3.2rem)] leading-[1] tracking-[-0.03em] text-ink-950">
                  Five verdicts.
                  <br />
                  No silent <em className="text-signal-600">ambiguity.</em>
                </h2>
              </div>
              <p className="max-w-sm text-[13px] leading-relaxed text-ink-500">
                States are ordered by severity and backed by configurable thresholds. The
                interface never reduces a connection to a colour without an explanation.
              </p>
            </div>
            <div className="mt-10 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {RISK_STATES.map((state, index) => (
                <div
                  key={state.label}
                  className={`rounded-2xl border p-4 ${state.className}`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[9px] uppercase tracking-[0.16em] opacity-60">
                      0{index + 1}
                    </span>
                    <span className={`h-2 w-2 rounded-full ${state.dot}`} />
                  </div>
                  <p className="mt-6 text-sm font-semibold">{state.label}</p>
                  <p className="mt-1.5 text-[11px] leading-relaxed opacity-75">{state.copy}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Trust */}
        <section id="trust" className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <div className="grid gap-12 lg:grid-cols-[0.85fr_1.15fr] lg:gap-20">
            <div>
              <Badge tone="outline">Data integrity</Badge>
              <h2 className="mt-4 font-display text-[clamp(2.2rem,4vw,3.4rem)] leading-[0.98] tracking-[-0.03em] text-ink-950">
                Built to say
                <br />
                <em className="text-signal-600">&ldquo;I don&apos;t know.&rdquo;</em>
              </h2>
              <p className="mt-5 text-[14px] leading-relaxed text-ink-500">
                A travel tool that invents certainty is worse than no tool. Fog Mode separates
                evidence from inference, labels simulated data at every layer, and treats missing
                transfer times as unknown rather than zero.
              </p>
              <div className="mt-7 rounded-2xl border border-[#ead9a8] bg-[#fdf7e7] p-4">
                <p className="flex items-center gap-2 text-xs font-semibold text-[#8a5a00]">
                  <FlaskConical className="h-4 w-4" /> This demo is fully simulated
                </p>
                <p className="mt-1.5 text-[11px] leading-relaxed text-[#8a5a00]/75">
                  Fictional trains, local mock provider, no live railway credentials. The
                  provider abstraction is ready for a real integration, but nothing here claims
                  to be live.
                </p>
              </div>
            </div>

            <div className="space-y-3">
              {[
                {
                  icon: CircleDot,
                  title: "Unknown is a first-class state",
                  copy: "A missing platform transfer time, estimated arrival, timestamp, confidence or provider status yields Unverified — with the blocking reason exposed.",
                },
                {
                  icon: FlaskConical,
                  title: "Simulation is never disguised",
                  copy: "Every simulated journey, analysis and notification is labelled. Demo controls are disabled in production and separated from the risk engine.",
                },
                {
                  icon: ShieldCheck,
                  title: "Deterministic, testable logic",
                  copy: "The risk engine is pure and threshold-driven. Midnight crossings, stale data, cancellations and negative buffers all have dedicated tests.",
                },
                {
                  icon: BellRing,
                  title: "Alerts that do not spam",
                  copy: "Delay, risk-change, stale-data and alternative notifications are deduplicated by key, so refreshing status cannot flood the notification centre.",
                },
              ].map((item) => (
                <div
                  key={item.title}
                  className="flex gap-4 rounded-2xl border border-ink-900/[0.08] bg-white/80 p-5 transition-colors hover:border-ink-900/15"
                >
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-signal-50 text-signal-700">
                    <item.icon className="h-4 w-4" />
                  </span>
                  <div>
                    <h3 className="text-sm font-semibold text-ink-900">{item.title}</h3>
                    <p className="mt-1 text-[12px] leading-relaxed text-ink-500">{item.copy}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Demo */}
        <section id="demo" className="border-t border-ink-900/[0.08] bg-ink-950 text-white">
          <div className="fog-layer absolute inset-x-0 h-96 opacity-10" />
          <div className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
            <div className="flex flex-wrap items-end justify-between gap-6">
              <div>
                <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-signal-400">
                  Four demo scenarios
                </p>
                <h2 className="mt-3 font-display text-[clamp(2.2rem,4vw,3.4rem)] leading-[0.98] tracking-[-0.03em]">
                  Break the connection.
                  <br />
                  <em className="text-signal-300">Watch it recover.</em>
                </h2>
              </div>
              <Link
                href="/demo"
                className="inline-flex h-11 items-center gap-2 rounded-full bg-white px-5 text-sm font-semibold text-ink-950 transition-colors hover:bg-signal-100"
              >
                Open demo lab <ArrowRight className="h-4 w-4" />
              </Link>
            </div>

            <div className="mt-10 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {SCENARIOS.map((scenario) => (
                <Link
                  key={scenario.id}
                  href={`/demo?scenario=${scenario.id}`}
                  className="group rounded-2xl border border-white/10 bg-white/[0.04] p-5 transition-all duration-300 hover:-translate-y-1 hover:border-white/25 hover:bg-white/[0.07]"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-white/35">
                      Scenario {scenario.id}
                    </span>
                    {scenario.tone === "risk" || scenario.tone === "missed" ? (
                      <TriangleAlert className="h-4 w-4 text-[#f0a184]" />
                    ) : (
                      <Sparkles className="h-4 w-4 text-signal-300" />
                    )}
                  </div>
                  <p className="mt-7 text-lg font-semibold tracking-[-0.02em]">{scenario.label}</p>
                  <p className="mt-1 text-[12px] text-white/45">{scenario.copy}</p>
                  <div className="mt-4 flex items-center justify-between border-t border-white/10 pt-3">
                    <span className="font-mono text-xs text-white/70">{scenario.delay} delay</span>
                    <ArrowRight className="h-3.5 w-3.5 text-white/30 transition-transform group-hover:translate-x-1" />
                  </div>
                </Link>
              ))}
            </div>

            <div className="mt-10 flex flex-wrap items-center justify-between gap-4 border-t border-white/10 pt-6">
              <p className="flex items-center gap-2 text-[11px] text-white/40">
                <MapPin className="h-3.5 w-3.5" /> Bengaluru → Vijayawada via Chennai Central
              </p>
              <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-white/30">
                fictional trains · local provider · no real bookings
              </p>
            </div>
          </div>
        </section>

        {/* CTA */}
        <section className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <div className="relative overflow-hidden rounded-[1.75rem] border border-ink-900/10 bg-white p-8 sm:p-12">
            <div className="absolute -right-20 -top-20 h-64 w-64 rounded-full bg-signal-100 blur-3xl" />
            <div className="relative flex flex-wrap items-center justify-between gap-8">
              <div className="max-w-lg">
                <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-signal-600">
                  The demo passenger is waiting
                </p>
                <h2 className="mt-3 font-display text-4xl leading-[1] tracking-[-0.03em] text-ink-950">
                  See the whole story in one screen.
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-ink-500">
                  Dashboard, journey detail, risk arithmetic, alternatives, notifications and
                  simulation controls — all wired to a local FastAPI backend and PostgreSQL.
                </p>
              </div>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Link href="/dashboard" className={buttonClass("primary", "lg")}>
                  Enter dashboard <ArrowRight className="h-4 w-4" />
                </Link>
                <Link href="/planner" className={buttonClass("secondary", "lg")}>
                  Plan a trip
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="relative z-10 border-t border-ink-900/[0.08]">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-8 text-[11px] text-ink-400 sm:px-8">
          <p>Fog Mode — connection intelligence for rail travel. Hackathon demonstration.</p>
          <p className="font-mono text-[9px] uppercase tracking-[0.16em]">
            Next.js · FastAPI · PostgreSQL · simulated provider
          </p>
        </div>
      </footer>
    </div>
  );
}
