interface Props {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  /** すべてを選ぶときの名前。省くと、必ずどれかを選ぶ */
  all?: string;
  onChange: (value: string) => void;
}

export function Select({ label, value, options, all, onChange }: Props) {
  return (
    <label>
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {all !== undefined && <option value="">{all}</option>}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}
