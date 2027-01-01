import { Top } from "../components/Public";
export default function Page() {
  return (
    <>
      <Top />
      <main className="access">
        <h2>Support</h2>
        <p>
          Contact your deployment administrator with the time, source name and
          error message. Check worker availability in Overview. For local
          installation and backup guidance see README.md and docs/RELEASE-GUIDE.md.
        </p>
        <a href="/demo">Explore the demo →</a>
      </main>
    </>
  );
}
