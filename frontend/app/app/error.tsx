"use client";
export default function ErrorView({ reset }: { reset: () => void }) {
  return (
    <main>
      <h2>Unable to open workspace</h2>
      <button onClick={reset}>Retry</button>
    </main>
  );
}
