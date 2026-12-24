'use client';

import * as React from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getTalkSummary } from '@/lib/api/talks';

/** An ended call's summary, asked for again while it is still being written. */
export function useCallSummary(talkId: string, enabled: boolean, inviteToken?: string) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ['talk-summary', talkId],
    queryFn: () => getTalkSummary(talkId, inviteToken),
    enabled,
    // The summary is stored a few seconds after the call ends; keep asking
    // for up to a minute instead of showing an error straight away.
    retry: 20,
    retryDelay: 3000,
    refetchInterval: (q) => (q.state.data?.writing ? 5000 : false),
  });
  const writing = query.data?.writing;
  // What was agreed comes from the summary, so the list is read again with it.
  React.useEffect(() => {
    if (writing === false) {
      void queryClient.invalidateQueries({ queryKey: ['follow-ups', talkId] });
    }
  }, [writing, talkId, queryClient]);
  return query;
}
