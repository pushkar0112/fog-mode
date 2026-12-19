"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSWRConfig } from "swr";
import { UserPlus } from "lucide-react";
import { api } from "@/services/api";
import { ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/field";

export default function RegisterPage() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await api.register({ full_name: fullName, email, password });
      await mutate(() => true, undefined, { revalidate: true });
      router.push("/dashboard");
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Unable to create account. Please try again.",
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
            <UserPlus className="h-4 w-4" />
          </span>
          <div>
            <h1 className="text-xl font-semibold tracking-[-0.03em] text-ink-900">
              Create your account
            </h1>
            <p className="text-xs text-ink-500">Monitor your rail connections privately.</p>
          </div>
        </div>

        <form onSubmit={onSubmit} className="mt-6 space-y-4">
          <Field label="Full name" htmlFor="full_name">
            <Input
              id="full_name"
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
              minLength={2}
              autoComplete="name"
              placeholder="Aarav Sharma"
            />
          </Field>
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
          <Field label="Password (8+ characters)" htmlFor="password">
            <Input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              autoComplete="new-password"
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
            Create account
          </Button>
        </form>

        <p className="mt-5 text-center text-xs text-ink-500">
          Already registered?{" "}
          <Link href="/login" className="font-semibold text-signal-700 hover:underline">
            Sign in
          </Link>
        </p>
      </Card>
    </main>
  );
}
