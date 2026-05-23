import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, Route, Routes } from "react-router-dom";

import Reader from "./pages/Reader";
import Today from "./pages/Today";
import { authedFetch, getPassword, setPassword } from "./lib/auth";

function PasswordGate({ onSet }: { onSet: () => void }) {
  const [value, setValue] = useState("");
  return (
    <div className="mx-auto mt-32 max-w-sm rounded-lg border border-slate-200 bg-white p-6 shadow dark:border-slate-700 dark:bg-slate-800">
      <h1 className="mb-2 text-xl font-semibold">feed</h1>
      <p className="mb-4 text-sm text-slate-500">Enter your basic-auth password.</p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setPassword(value);
          onSet();
        }}
      >
        <input
          type="password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          autoFocus
          className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100"
        />
        <button
          type="submit"
          className="mt-3 w-full rounded bg-slate-900 px-3 py-2 text-white hover:bg-slate-800 dark:bg-slate-100 dark:text-slate-900"
        >
          Save
        </button>
      </form>
    </div>
  );
}

function HealthBadge() {
  const { data, error, isLoading } = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      const res = await authedFetch("/api/health");
      if (!res.ok) throw new Error(`${res.status}`);
      return res.json();
    },
  });

  if (isLoading) return <span className="text-slate-500">checking…</span>;
  if (error) return <span className="text-red-600">api: error</span>;
  return <span className="text-emerald-600">api: {data?.status ?? "?"}</span>;
}

export default function App() {
  const [hasPassword, setHasPassword] = useState(!!getPassword());

  if (!hasPassword) return <PasswordGate onSet={() => setHasPassword(true)} />;

  return (
    <div className="mx-auto max-w-3xl p-4 sm:p-6">
      <header className="mb-6 flex items-baseline justify-between">
        <Link to="/" className="text-2xl font-semibold hover:underline">
          feed
        </Link>
        <HealthBadge />
      </header>
      <Routes>
        <Route path="/" element={<Today />} />
        <Route path="/reader/:id" element={<Reader />} />
      </Routes>
    </div>
  );
}
