import { Top } from "../components/Public";
export default function Page() {
  return (
    <>
      <Top />
      <main className="access">
        <h2>Documentation</h2>
        <p>
          Choose a source, open Schema, then use Ask. Start with “Show
          appointments” in healthcare, choose Count and ask “By region”. Open
          SQL and interpretation for bound parameters. Save a result for reuse
          or create a report.
        </p>
        <a href="/demo">Explore the demo →</a>
      </main>
    </>
  );
}
