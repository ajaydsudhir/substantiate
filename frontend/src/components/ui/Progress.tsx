export function Progress({
  value,
  max = 100,
  label,
}: {
  value: number;
  max?: number;
  label: string;
}) {
  return (
    <progress
      className="h-2 w-full accent-accent"
      value={value}
      max={max}
      aria-label={label}
    />
  );
}
