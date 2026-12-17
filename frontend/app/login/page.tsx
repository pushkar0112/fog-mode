"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSWRConfig } from "swr";
import { LockKeyhole } from "lucide-react";
import { api } from "@/services/api";
import { ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/field";

export default function LoginPage() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await api.login({ email, password });
      await mutate(() => true, undefined, { revalidate: true });
      router.push("/dashboard");
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Unable to sign in. Please check your credentials.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-mist-50 px-4 py-12">
      <Card className="w-full max-w-md p-7">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-ink-900 text-white">
            <LockKeyhole className="h-4 w-4" />
          </span>
          <div>
            <h1 className="text-xl font-semibold tracking-[-0.03em] text-ink-900">
              Sign in to Fog Mode
            </h1>
            <p className="text-xs text-ink-500">Access your monitored journeys and alerts.</p>
          </div>
        </div>

        <form onSubmit={onSubmit} className="mt-6 space-y-4">
          <Field label="Email address" htmlFor="email">
            <Input
              id="email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoComplete="email"
              placeholder="passenger@example.com"
            />
          </Field>
          <Field label="Password" htmlFor="password">
            <Input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              autoComplete="current-password"
              placeholder="••••••••"
            />
          </Field>

          {error ? (
            <p
              role="alert"
              className="rounded-xl border border-[#e3b1be] bg-[#fbf1f4] px-3.5 py-2.5 text-xs text-[#9c1d3d]"
            >
              {error}
            </p>
          ) : null}

          <Button type="submit" loading={loading} className="w-full">
            Sign in
          </Button>
        </form>

        <p className="mt-5 text-center text-xs text-ink-500">
          New to Fog Mode?{" "}
          <Link href="/register" className="font-semibold text-signal-700 hover:underline">
            Create an account
          </Link>
        </p>
      </Card>
    </main>
  );
}
