import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { fetchItem } from "../api/client";

// Tiny tag-allowlist sanitizer. Good enough for trusted-feed HTML; not a
// substitute for DOMPurify in a hostile environment.
const ALLOWED_TAGS = new Set([
  "p", "a", "img", "h1", "h2", "h3", "h4", "h5", "h6",
  "ul", "ol", "li", "strong", "em", "b", "i", "u",
  "code", "pre", "blockquote", "figure", "figcaption",
  "table", "thead", "tbody", "tr", "td", "th",
  "br", "hr", "span", "div", "small",
]);

function sanitize(html: string): string {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const walk = (node: Element) => {
    const kids = Array.from(node.children);
    for (const k of kids) {
      const tag = k.tagName.toLowerCase();
      if (!ALLOWED_TAGS.has(tag)) {
        // Replace with its text contents.
        const text = doc.createTextNode(k.textContent ?? "");
        k.replaceWith(text);
        continue;
      }
      // Strip event handlers + suspicious attributes.
      for (const attr of Array.from(k.attributes)) {
        if (attr.name.startsWith("on")) k.removeAttribute(attr.name);
        if (attr.name === "style") k.removeAttribute(attr.name);
        if (attr.name === "href" && attr.value.trim().toLowerCase().startsWith("javascript:")) {
          k.setAttribute("href", "#");
        }
        if (tag === "a") k.setAttribute("rel", "noreferrer noopener");
        if (tag === "a") k.setAttribute("target", "_blank");
      }
      walk(k);
    }
  };
  walk(doc.body);
  return doc.body.innerHTML;
}

export default function Reader() {
  const { id } = useParams();
  const { data, isLoading, error } = useQuery({
    queryKey: ["item", id],
    queryFn: () => fetchItem(id!),
    enabled: !!id,
  });

  if (isLoading) return <p className="p-6 text-slate-500">Loading…</p>;
  if (error || !data) return <p className="p-6 text-red-600">Failed to load article.</p>;

  const body = data.content_html ? sanitize(data.content_html) : null;

  return (
    <article className="mx-auto max-w-2xl px-2">
      <Link to="/" className="text-sm text-slate-500 hover:underline">← back to today</Link>
      <h1 className="mb-2 mt-4 text-2xl font-semibold">{data.title}</h1>
      <p className="mb-6 text-sm text-slate-500">
        {data.feed_name}
        {data.features?.reading_minutes != null && ` · ${data.features.reading_minutes} min read`}
        {" · "}
        <a href={data.url} target="_blank" rel="noreferrer" className="hover:underline">original</a>
      </p>
      {body ? (
        <div className="prose-feed" dangerouslySetInnerHTML={{ __html: body }} />
      ) : data.content_text ? (
        <pre className="whitespace-pre-wrap font-sans text-base leading-relaxed">{data.content_text}</pre>
      ) : (
        <p className="text-slate-500">No extracted content available — try the original link above.</p>
      )}
    </article>
  );
}
