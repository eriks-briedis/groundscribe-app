import './Spinner.css';

export interface SpinnerProps {
  /** What is happening, announced to screen readers and shown when `showLabel` is set. */
  label?: string;
  size?: number;
  showLabel?: boolean;
}

/** Work in progress. With reduced motion the ring stays still and the label carries it. */
export function Spinner({ label = 'Loading', size = 18, showLabel = false }: SpinnerProps) {
  return (
    <span className="spinner" role="status">
      <span className="spinner__ring" style={{ width: size, height: size }} aria-hidden="true" />
      <span className={showLabel ? 'spinner__label' : 'visually-hidden'}>{label}</span>
    </span>
  );
}
