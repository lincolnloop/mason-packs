"""`sentry-investigation/1`: what an investigation of one Sentry error found.

`sentry-investigation` writes one for a finding the triage couldn't call fixable (`investigate`),
or for a brief naming an error. It is kept under a key made from the error's fingerprint, so
there is one document per error: a later investigation of the same error replaces it, and mason
keeps the earlier one as a previous version. `sentry-errors` reads it before its next triage,
so a cause the investigation found becomes evidence for the next verdict.

The document says what the cause is and how sure it is, the evidence for it, what was ruled
out, which other errors it explains, the verdict it recommends to the next triage, the fix when
one is clear, the data outside the project that would settle what the project can't, and the
next steps. See schemas/sentry-investigation.md.
"""

import re
from typing import Any

from artifacts.api import ENVELOPE_FIELDS, RUN_ID_PATTERN, Checker, check_envelope, run_line

SCHEMA = 'sentry-investigation/1'
WORKFLOW = 'sentry-investigation'
FIELDS = (
    'run',
    'fingerprint',
    'finding',
    'answer',
    'cause',
    'evidence',
    'ruled_out',
    'explains',
    'verdict',
    'fix',
    'data_needed',
    'next_steps',
)
# How sure the investigation is of the cause.
CAUSE_STATUSES = ('found', 'likely', 'unknown')
EVIDENCE_STATUSES = ('verified', 'inferred')
# The verdict it recommends to the next triage: a finding's kinds in sentry-errors.
VERDICTS = ('code_fix', 'investigate', 'data_fix', 'archive', 'external')
# `<class>/<area>/<slug>`, as sentry-errors writes a finding's fingerprint.
FINGERPRINT = re.compile(r'^[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*$')
# `<workflow>/<key>#<id>`, as `mason run --finding` takes it.
FINDING_REF = re.compile(r'^[a-z0-9][a-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*#[A-Za-z0-9._-]+$')
CAUSE_LABELS = {'found': 'Found', 'likely': 'Likely', 'unknown': 'Not found'}
VERDICT_LABELS = {
    'code_fix': 'Fixable: a person may approve it for sentry-fixes',
    'investigate': 'Still needs analysis',
    'data_fix': 'Bad data: the code is right',
    'archive': 'Noise: archive or resolve it in Sentry',
    'external': 'Not ours: upstream, or another repository',
}


def validate(artifact: Any) -> list[str]:
    checker = Checker()
    if not checker.object(artifact, '$', ENVELOPE_FIELDS + FIELDS):
        return checker.errors
    check_envelope(checker, artifact, SCHEMA)
    checker.string(artifact.get('run'), '$.run', pattern=RUN_ID_PATTERN, pattern_hint='a run id')
    checker.string(
        artifact.get('fingerprint'),
        '$.fingerprint',
        pattern=FINGERPRINT,
        pattern_hint='<class>/<area>/<slug>',
    )
    checker.string(
        artifact.get('finding'),
        '$.finding',
        nullable=True,
        pattern=FINDING_REF,
        pattern_hint='<workflow>/<key>#<id>',
    )
    checker.string(artifact.get('answer'), '$.answer')
    cause = artifact.get('cause')
    if checker.object(cause, '$.cause', ('status', 'summary')):
        checker.choice(cause.get('status'), '$.cause.status', CAUSE_STATUSES)
        checker.string(cause.get('summary'), '$.cause.summary')

    def evidence(value: Any, path: str) -> None:
        if checker.object(value, path, ('ref', 'note', 'status')):
            checker.string(value.get('ref'), f'{path}.ref')
            checker.string(value.get('note'), f'{path}.note')
            checker.choice(value.get('status'), f'{path}.status', EVIDENCE_STATUSES)

    def ruled_out(value: Any, path: str) -> None:
        if checker.object(value, path, ('cause', 'why')):
            checker.string(value.get('cause'), f'{path}.cause')
            checker.string(value.get('why'), f'{path}.why')

    def explains(value: Any, path: str) -> None:
        checker.string(value, path, pattern=FINGERPRINT, pattern_hint='<class>/<area>/<slug>')

    def data_needed(value: Any, path: str) -> None:
        if checker.object(value, path, ('source', 'look_for')):
            checker.string(value.get('source'), f'{path}.source')
            checker.string(value.get('look_for'), f'{path}.look_for')

    checker.array(artifact.get('evidence'), '$.evidence', evidence, min_items=1)
    checker.array(artifact.get('ruled_out'), '$.ruled_out', ruled_out)
    checker.array(artifact.get('explains'), '$.explains', explains)
    verdict = artifact.get('verdict')
    checker.choice(verdict, '$.verdict', VERDICTS)
    fix = artifact.get('fix')
    if fix is not None and checker.object(fix, '$.fix', ('summary', 'files')):
        checker.string(fix.get('summary'), '$.fix.summary')
        checker.string_array(fix.get('files'), '$.fix.files', min_items=1)
    checker.array(artifact.get('data_needed'), '$.data_needed', data_needed)
    checker.string_array(artifact.get('next_steps'), '$.next_steps', min_items=1)
    # A fixable verdict rests on a cause found and a fix described: the triage's own rule.
    if verdict == 'code_fix':
        if isinstance(cause, dict) and cause.get('status') != 'found':
            checker.error('$.verdict', "is code_fix only when $.cause.status is 'found'")
        if fix is None:
            checker.error('$.fix', 'is required when $.verdict is code_fix')
    return checker.errors


def key(fingerprint: str) -> str:
    """The result's key: the fingerprint, with `.` for `/`, which a key can't hold."""
    if not FINGERPRINT.fullmatch(fingerprint):
        raise ValueError(f'{fingerprint!r} is not a fingerprint (<class>/<area>/<slug>)')
    return fingerprint.replace('/', '.')


def title(investigation: dict[str, Any]) -> str:
    return f'Sentry investigation: {investigation["fingerprint"]}'


def body(investigation: dict[str, Any], run: dict[str, Any]) -> str:
    """The investigation as a page for the person deciding what to do next."""
    cause = investigation['cause']
    lines = [f'**{title(investigation)}.**', '']
    if investigation['finding']:
        lines += [f'Investigates `{investigation["finding"]}`.', '']
    lines += [
        investigation['answer'].strip(),
        '',
        f'**Verdict:** {VERDICT_LABELS[investigation["verdict"]]}.',
        '',
        '## Cause',
        '',
        f'**{CAUSE_LABELS[cause["status"]]}.** {cause["summary"].strip()}',
        '',
        '## Evidence',
        '',
    ]
    lines += [
        f'- `{e["ref"]}`: {e["note"].strip()} ({e["status"]})' for e in investigation['evidence']
    ]
    if investigation['ruled_out']:
        lines += ['', '## Ruled out', '']
        lines += [f'- {r["cause"].strip()}: {r["why"].strip()}' for r in investigation['ruled_out']]
    if investigation['explains']:
        lines += ['', '## Also explains', '']
        lines += [f'- `{fingerprint}`' for fingerprint in investigation['explains']]
    if fix := investigation['fix']:
        files = ', '.join(f'`{f}`' for f in fix['files'])
        lines += ['', '## The fix', '', fix['summary'].strip(), '', f'Files: {files}.']
    if investigation['data_needed']:
        lines += ['', '## Data that would settle it', '']
        lines += [
            f'- {d["source"].strip()}: {d["look_for"].strip()}'
            for d in investigation['data_needed']
        ]
    lines += ['', '## Next steps', '']
    lines += [f'- {step.strip()}' for step in investigation['next_steps']]
    lines += ['', f'<sub>Made by {run_line(run)}.</sub>', '']
    return '\n'.join(lines)


def manifest(
    investigation: dict[str, Any], body_file: str, data_file: str, category: str | None = None
) -> dict[str, Any]:
    """The `result/1` manifest that keeps the investigation under its fingerprint's key."""
    found = {
        'schema': 'result/1',
        'key': key(investigation['fingerprint']),
        'title': title(investigation),
        'body': body_file,
        'files': [data_file],
    }
    if category:
        found['category'] = category
    return found
