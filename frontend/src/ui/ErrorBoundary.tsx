/**
 * Contains an error thrown while rendering what is inside it.
 *
 * Without a boundary React unmounts the whole tree, which the person sees as
 * a blank page. With one, only the part that failed is replaced by `fallback`.
 */
import { Component, type ReactNode } from 'react';

export interface ErrorBoundaryProps {
  /** Shown in place of the children. `retry` renders the children again. */
  fallback: (error: Error, retry: () => void) => ReactNode;
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  override state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(thrown: unknown): ErrorBoundaryState {
    return { error: thrown instanceof Error ? thrown : new Error(String(thrown)) };
  }

  private readonly retry = () => this.setState({ error: null });

  override render(): ReactNode {
    const { error } = this.state;
    return error ? this.props.fallback(error, this.retry) : this.props.children;
  }
}
