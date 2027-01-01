import { Top } from "../components/Public";
export default function Page() {
  return (
    <>
      <Top />
      <main className="access">
        <h2>Privacy</h2>
        <p>
          Your session uses an HttpOnly cookie. Account details and question
          text persist on the host. Analytical result payloads are encrypted.
          Ask your administrator about retention and deletion. Local model
          requests include the question and approved schema context.
        </p>
        <a href="/demo">Explore the demo →</a>
      </main>
    </>
  );
}
