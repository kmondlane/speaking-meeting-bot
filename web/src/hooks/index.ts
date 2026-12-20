/**
 * Hooks barrel export.
 */

export {
  useTalkEvents,
  type UseTalkEventsOptions,
  type UseTalkEventsReturn,
} from './use-talk-events';

export {
  useFocusTrap,
  useEscapeKey,
  useModalAccessibility,
} from './use-focus-trap';

export {
  usePeopleChanges,
  refreshStatuses,
  STATUS_QUERIES,
  PEOPLE_CHANGES_EVERY_MS,
} from './use-people-changes';
