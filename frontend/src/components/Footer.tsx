import Link from "next/link";

export function Footer() {
  return (
    <footer className="border-t border-line bg-surface">
      <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-6 px-4 py-10 sm:flex-row sm:items-center sm:px-6 lg:px-8">
        <div>
          <p className="font-mono text-sm font-semibold text-ink">EduSim-Agent</p>
          <p className="mt-1 text-sm text-muted">
            Multi-agent System Design interview simulator powered by FastMCP, Hybrid RAG, and QLoRA.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-5 text-sm text-muted">
          <Link href="/" className="whitespace-nowrap hover:text-ink">
            Home
          </Link>
          <Link href="/about" className="whitespace-nowrap hover:text-ink">
            About
          </Link>
          <Link href="/contact" className="whitespace-nowrap hover:text-ink">
            Contact
          </Link>
          <Link href="/login" className="whitespace-nowrap hover:text-ink">
            Sign in
          </Link>
        </div>
      </div>
    </footer>
  );
}
