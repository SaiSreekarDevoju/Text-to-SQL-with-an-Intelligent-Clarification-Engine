import { Top } from "../components/Public";
export default function Page() {
  return (
    <>
      <Top />
      <main className="access">
        <h2>Security</h2>
        <p>
          Report security concerns privately to the deployment administrator.
          Provide a timestamp and request ID. Never share passwords, tokens or
          confidential data.
        </p>
        <a href="/demo">Explore the demo →</a>
      </main>
    </>
  );
}
