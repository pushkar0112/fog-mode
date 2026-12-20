"use client";

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { ArrowRight, Footprints, Luggage } from "lucide-react";
import { api } from "@/services/api";
import { demonstrationPayload } from "@/lib/demo-connection";
import { formatSignedMinutes } from "@/lib/format";
import { formatMinuteValue } from "@/lib/personalisation";
import { riskStyle } from "@/lib/risk";
import { Button } from "@/components/ui/button";
import styles from "./delay.module.css";

export function DelayComparison() {
  const [delay, setDelay] = useState(45);
  const { data, error, mutate } = useSWR(
    ["/connections/compare-demo", delay],
    () => api.compareConnections(demonstrationPayload(delay)),
    { keepPreviousData: false, shouldRetryOnError: false },
  );
  return (
    <section className={styles.story} aria-labelledby="delay-title">
      <div className={styles.intro}>
        <p className={styles.kicker}>Demo lab · Simulated journey</p>
        <h1 id="delay-title">One delay.<br/>Two passengers.<br/><span>Different outcomes.</span></h1>
        <p className="text-sm text-ink-500">Both change trains in Chennai. One needs more time to cross the station with luggage.</p>
        <div role="group" aria-label="Incoming train delay" className={styles.switcher}>
          {[0,45,75,95].map(n => (
            <button type="button" key={n} aria-pressed={delay === n} onClick={() => setDelay(n)}>
              {n ? '+' + n + ' min' : 'On time'}
            </button>
          ))}
        </div>
      </div>
      <div className={styles.panel} aria-live="polite" aria-atomic="true">
        {error ? (
          <div role="alert">Couldn’t compare these journeys. <Button variant="secondary" onClick={() => void mutate()}>Retry</Button></div>
        ) : data ? (
          <>
            <p className="text-sm font-semibold">{data.available_transfer_minutes < 0
              ? formatMinuteValue(-data.available_transfer_minutes) + " after departure"
              : formatMinuteValue(data.available_transfer_minutes) + " between trains"} · {data.delay_minutes} min delay</p>
            <div className={styles.pair}>
              {data.passengers.map((p,i) => {
                const Icon = i === 0 ? Footprints : Luggage;
                const risk = riskStyle(p.risk_level);
                return (
                  <article key={p.label} data-testid={'margin-' + i}>
                    <h2><Icon size={16} aria-hidden/>{p.label}</h2>
                    <strong>{formatSignedMinutes(p.remaining_margin_minutes)}</strong>
                    <p className="flex items-center gap-2 font-semibold"><span className={'size-2 rounded-full ' + risk.dot}/>{risk.label}</p>
                    <p className="mt-2 text-ink-500">{formatMinuteValue(p.walking_requirement_minutes)} walk<br/>{formatMinuteValue(p.personalised_required_minutes)} total needed</p>
                  </article>
                );
              })}
            </div>
            <p className="text-xs text-ink-500">Both include 10 min to board and an 8 min buffer.</p>
            <Link href="/profiles" className={styles.link}>See the 45 min breakdown <ArrowRight size={16}/></Link>
          </>
        ) : <p role="status">Calculating both transfer margins…</p>}
      </div>
    </section>
  );
}
