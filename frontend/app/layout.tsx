import "./style.css";
import "./product.css";
import "./workspace.css";
export const metadata = {
  title: "IntentSQL · Ask in English",
  description: "Text-to-SQL with Intelligent Clarification Engine",
  openGraph: {
    title: "IntentSQL",
    description: "Explore your data in plain English.",
  },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html:
              "try{document.documentElement.dataset.theme=localStorage.theme||'dark'}catch{}",
          }}
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
