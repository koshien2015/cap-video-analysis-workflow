import { useState, type ReactNode } from "react";

import type { Sheet } from "../../../../../shared/inputs";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import type { ScreenModel } from "./useGameScreen";

interface TextProps {
  id: string;
  label: string;
  value: string;
  disabled?: boolean;
  numeric?: boolean;
  error?: string | null;
  onCommit: (text: string) => void;
}

/** 打ち終えたとき（ほかを押すか Enter）に渡す。 */
function Text({ id, label, value, disabled, numeric, error, onCommit }: TextProps) {
  const [text, setText] = useState(value);
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={text}
        disabled={disabled}
        inputMode={numeric ? "decimal" : undefined}
        className={numeric ? styles.short : undefined}
        maxLength={numeric ? 10 : 500}
        autoComplete="off"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => onCommit(text)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.nativeEvent.isComposing) e.currentTarget.blur();
        }}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className={styles.error}>
          {error}
        </p>
      )}
    </div>
  );
}

interface PanelProps {
  model: ScreenModel;
  sheet: Sheet;
  /** 映像から求めた平均球速の表示 */
  mean: string;
  children: ReactNode;
}

export function InputPanel({ model, sheet, mean, children }: PanelProps) {
  const { input, ball } = model;
  const off = input.isPitch === false;
  return (
    <section className={ui.card} aria-label="入力">
      <div className={styles.rows}>
        <div className={styles.choices} role="group" aria-label="投球か">
          <button type="button" aria-pressed={input.isPitch === true} onClick={() => model.setPitch(true)}>
            投球
          </button>
          <button type="button" aria-pressed={off} onClick={() => model.setPitch(false)}>
            <kbd>0</kbd> 投球ではない
          </button>
        </div>
        <div className={styles.choices} role="group" aria-label="結果">
          {sheet.outcomes.map((o, i) => (
            <button
              key={o.key}
              type="button"
              disabled={off}
              aria-pressed={input.isPitch === true && input.outcome === o.key}
              onClick={() => model.setOutcome(o.key)}
            >
              <kbd>{i + 1}</kbd> {o.label}
            </button>
          ))}
        </div>
      </div>
      <div className={styles.fields}>
        <div className={styles.field}>
          <label htmlFor="pitch-type">球種（分かる球だけ）</label>
          <select
            id="pitch-type"
            disabled={off}
            value={input.pitchType ?? ""}
            onChange={(e) => model.setType(e.target.value)}
          >
            <option value="">未入力</option>
            {sheet.pitchTypes.map((label, i) => (
              <option key={label} value={i}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <Text
          key={`speed ${ball?.key} ${input.speed}`}
          id="speed"
          label="初速 km/h（ガンで測った球）"
          value={input.speed === null ? "" : String(input.speed)}
          disabled={off}
          numeric
          error={model.speedError}
          onCommit={model.setSpeed}
        />
        <div className={styles.field}>
          <label htmlFor="mean-speed">平均 km/h（映像から）</label>
          <output id="mean-speed" className={styles.mean}>
            {mean}
          </output>
        </div>
        <Text
          key={`memo ${ball?.key} ${input.memo}`}
          id="memo"
          label="メモ"
          value={input.memo}
          onCommit={model.setMemo}
        />
      </div>
      <p className={ui.sub}>結果を選ぶと「投球」になる。投球練習は「打者なし」。もう一度押すと取り消す。</p>
      {children}
    </section>
  );
}
