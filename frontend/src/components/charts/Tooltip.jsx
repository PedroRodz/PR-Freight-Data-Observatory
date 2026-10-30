/**
 * Hover tooltip shared by charts and the map. Position is relative to the nearest
 * positioned ancestor; it flips to the left near the right edge so it never clips.
 * Tooltips repeat information that is also in the table view — they are a convenience,
 * never the only way to get a value.
 */
export function Tooltip({ x, y, containerWidth, children }) {
  if (x === null || x === undefined) return null;
  const flip = containerWidth && x > containerWidth - 220;
  return (
    <div
      className="tooltip"
      role="presentation"
      style={{ left: flip ? undefined : x + 14, right: flip ? containerWidth - x + 14 : undefined, top: y + 14 }}
    >
      {children}
    </div>
  );
}
