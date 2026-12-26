import Link from "next/link";
import { MODEL_PAGES } from "@/lib/model-pages";

// A quiet row of text links; the only thing the model pages add to the home
// page.
export function ModelLinks({ title, except }) {
  return (
    <nav aria-label={title} className="mt-8 text-sm">
      <h2 className="mb-1 font-semibold text-gray-900">{title}</h2>
      <ul className="flex flex-wrap gap-x-5">
        {MODEL_PAGES.filter((page) => page.slug !== except).map((page) => (
          <li key={page.slug}>
            <Link
              href={`/prices/${page.slug}`}
              className="inline-block py-2 text-blue-700 underline-offset-4 hover:underline"
            >
              {page.name}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
