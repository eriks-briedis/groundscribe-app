import type { MenuItem } from '@/ui/Menu';

import type { ProjectReview } from './useProjectReview';

/** The review in the header's menu, where the header has no room for its buttons: the notes, and a new review. */
export function reviewMenuItems(review: ProjectReview, showReview: () => void): MenuItem[] {
  return [
    { id: 'review', label: review.waiting === null ? 'Review' : `Review · ${review.waiting}`, onSelect: showReview },
    { id: 'review-article', label: 'Review article', onSelect: review.openForm },
  ];
}
