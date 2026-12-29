/** Typo-tolerant instant fuzzy search (prefix, substring, token, edit distance). */

function editDistance(a: string, b: string): number {
  const m = a.length;
  const n = b.length;
  if (Math.abs(m - n) > 2) return 99;
  const dp = Array.from({ length: m + 1 }, () => new Array<number>(n + 1).fill(0));
  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
    }
  }
  return dp[m][n];
}

export function fuzzyScore(query: string, target: string, extra = ""): number {
  const q = query.trim().toLowerCase();
  if (!q) return 1;
  const hay = `${target} ${extra}`.toLowerCase();
  if (hay.includes(q)) return 100 - Math.min(40, hay.indexOf(q));
  const qTokens = q.split(/\s+/).filter(Boolean);
  const hTokens = hay.split(/[\s\-()/,]+/).filter(Boolean);

  let score = 0;
  for (const qt of qTokens) {
    let best = 0;
    for (const ht of hTokens) {
      if (ht.startsWith(qt)) {
        best = Math.max(best, 80);
      } else if (ht.includes(qt)) {
        best = Math.max(best, 60);
      } else if (qt.length >= 3) {
        const d = editDistance(qt, ht);
        const maxAllowed = qt.length >= 6 ? 2 : 1;
        if (d <= maxAllowed) {
          best = Math.max(best, 45 - d * 12);
        }
      }
    }
    if (best === 0) return 0;
    score += best;
  }
  return score;
}
