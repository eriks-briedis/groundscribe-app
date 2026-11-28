import { Banner } from '@/ui/Banner';

/** A refusal that belongs to the whole form, announced, just above its button. */
export function FormRefusal({ message }: { message: string | null }) {
  if (message === null) return null;
  return <Banner tone="error">{message}</Banner>;
}
