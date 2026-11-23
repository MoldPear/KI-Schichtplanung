"""Explicit experiment policy. This is not a legal release."""
POLICY = dict(name='adult_8h_11h_calendar_replacement_experiment',
              daily=480, weekly=2880, rest=660, continuous=360,
              break_threshold=360, break_minutes=30, max_days=6,
              replacement=2100, minimum_start_gap=0,
              minimum_duty=180, slot=15, include_minors=False,
              contract_minimum_hard=False)


def replacement_starts():
    """35h blocks containing a whole Monday-Saturday, inside this week."""
    return [s for day in range(6)
            for s in range(max(0,day*1440-660),day*1440+1,15)
            if s+POLICY['replacement']<=10080]


BLOCKERS = [
    'Unknown actual work in adjacent weeks and external employment',
    'No confirmed state/holiday calendar or annual free-Sunday history',
    'Hypothetical training, availability, cap changes and reserve consent',
    'No individual legal/collective-agreement release or night-work health review',
    'Synthetic leave credit; contractual lower bounds are soft and reported',
    'Demand productivity and role minima are unvalidated assumptions',
]
