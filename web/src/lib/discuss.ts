export interface DiscussLinks {
  hn: string;
  reddit: string;
  x: string;
  lobsters: string;
}

export function discussLinks(url: string, _title: string): DiscussLinks {
  const u = encodeURIComponent(url);
  return {
    hn: `https://hn.algolia.com/?q=${u}`,
    reddit: `https://www.reddit.com/search?q=url%3A${u}`,
    x: `https://twitter.com/search?q=${u}`,
    lobsters: `https://lobste.rs/search?q=${u}&what=stories`,
  };
}
