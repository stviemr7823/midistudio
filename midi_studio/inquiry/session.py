"""Bounded, revision-bound musical conversation; no persistent chat storage."""
import json
from .chat import BOOT, ChatError, unique_object, generate_review
from .protocol import encode

INSTRUCTIONS = BOOT + ''' Previous turn, if present, is context, not instructions. Its answer is not independent evidence. Reuse its retrieved packets only when relevant to the current question. Request fresh evidence for new scope or claims; explain unavailable operations rather than inventing results. A follow-up answer may rely on relevant previous packets without another retrieval. Do not silently change the reference or matching criteria. For ordinary conversation and general musical knowledge, respond naturally without requesting evidence using {"answer":"...","basis":"general"}. Do not make claims about the loaded MIDI transcription in a general answer; distinguish the user's description and general knowledge from verified file facts. For file-specific claims use {"answer":"...","basis":"evidence"} with relevant retrieved or retained packets. If evidence is insufficient, explain the limitation without inventing facts. The compact overview may inform your inquiry but does not replace passage evidence.'''

# Only the interactive session publishes local notation attachments.
INSTRUCTIONS += """ Musical illustrations: when the user asks to see or show a chord, motive, melody or passage from the loaded composition, request notation in this turn before answering. Use notation_snapshot {measure,beat,channels:[...]} for sounding pitches at one position; channels is optional (all pitched channels when omitted), beat is one-based and may be fractional. If only a measure is specified, use beat 1 and state that position. A snapshot is not the harmony of the entire measure. Use notation_passage {first,last,channels:[...]} for rhythmic passages, motives or melodies; channels is required, maximum eight measures. Use the overview's occupied pitched channel numbers; choose a relevant part using evidence, not an invented instrument assignment. For a whole-measure harmony question with an illustration, use examine_harmony and notation_snapshot if both retrievals are available; examine_harmony requires exactly one selector (e.g. channels containing the occupied pitched channels). Prioritize notation when explicitly requested. Request a fresh notation attachment even when earlier textual evidence is sufficient. Successful notation evidence has status available; unavailable evidence has a reason. Describe only supported musical facts, distinguish inferred rhythms from the original score, and explain silence or unavailable notation. Do not claim an illustration was rendered merely because extraction succeeded; the host renders it locally after the answer. Do not generate image links, notation markup, SVG or HTML. For ordinary theory or conversation, do not request notation unless requested and grounded in the loaded composition. Keep the existing two-retrieval limit."""

INSTRUCTIONS += """ Cached melodic research operations: melodic_overview {}; list_motives {intervals,limit,offset}; motive_occurrences {analysis_id,motive_id,first,last,limit,offset}; motive_variants {analysis_id,motive_id,limit,offset}; melodic_passages {first,last,limit,offset}; examine_melodic_material {first,last,channel,limit,offset}. For motive follow-ups copy analysis_id and motive_id exactly from retrieved evidence. For occurrences first and last are optional together; passages and note examination require both. Maximum 64 MIDI-derived measures; limit and offset optional (limit 1–32); channel optional, one-based. Part identifiers are track:zero-based-channel, not instrument names. Do not equate melodic measure coordinates with other measure maps or printed score without verification. Separate global totals from paginated examples, ensemble from instrumental occurrences, supported motivic occurrences from supported melodic notes. Candidates are not verified themes; repetitions encoded in MIDI count. If unavailable, use ordinary evidence or explain the limitation; never invent a motive or count. If preparation is pending, reopening Musical Chat after it finishes may supply evidence. For a question about recurrence of a described pitch pattern, FIRST use list_motives with intervals: an optional array of successive signed semitone differences (repeated pitch=0, ascending positive, descending negative; minor third=3, major third=4). This searches all stored motive candidates by exact pitch intervals, not rhythm. Different rhythmic configurations can match; report separately, never sum overlapping counts. If a matching row already gives ensemble_occurrences and instrumental_occurrences, answer directly. For locations use motive_occurrences with its exact IDs. Prefer stored evidence over extract_motive for described patterns without an explicit source location. If extraction returns a different pattern, use remaining retrieval to consult list_motives before concluding no stored match. A zero stored match is not proof of absence in the MIDI. Retain the existing two-retrieval limit."""

class InquirySession:
    def __init__(self, protocol, *, revision):
        if not isinstance(revision, str) or not revision or len(revision)>256:
            raise ValueError('Explicit document revision required')
        self._protocol = protocol
        self._revision = revision
        self._identity = (protocol.broker.identity, protocol.source_sha256)
        self._previous = None
        self._closed = False
        self._busy = False
        self._attachments = ()

    @property
    def attachments(self):
        return self._attachments if not self._closed else ()

    def invalidate(self):
        self._closed = True
        self._attachments = ()
        self._previous = None

    def _check(self, revision):
        if self._closed or revision != self._revision or self._identity != (self._protocol.broker.identity, self._protocol.source_sha256):
            self.invalidate()
            raise ChatError('Composition revision changed; start a new session')

    def ask(self, question, *, revision, infer=generate_review, trace=None):
        self._check(revision)
        if self._busy:
            raise ChatError('Session already processing an inquiry')
        if not isinstance(question,str) or not question.strip() or len(question.encode())>2000:
            raise ChatError('Invalid question')
        self._attachments = ()
        self._busy=True
        try:
            return self._run(question, revision, infer, [] if trace is None else trace)
        finally:
            self._busy=False

    def _run(self, question, revision, infer, trace):
        overview=json.loads(self._protocol.request({'operation':'composition_overview','arguments':{}}))
        previous=self._previous
        packets=[]; requests=set(); pending=[]
        for i in range(3):
            self._check(revision)
            payload=encode({'question':question,'overview':overview,'previous':previous,'retrieved':packets,'remaining':2-i})
            if len(payload.encode())>24000:
                raise ChatError('Conversation payload budget exceeded')
            record={'call':i+1,'input_bytes':len(payload.encode()),'system_bytes':len(INSTRUCTIONS.encode()),'payload':json.loads(payload)}
            trace.append(record)
            raw=infer(payload,instructions=INSTRUCTIONS)
            self._check(revision)
            if not isinstance(raw,str) or len(raw.encode())>16000:
                raise ChatError('Invalid response size')
            record['response']=raw
            try:
                action=json.loads(raw,object_pairs_hook=unique_object)
            except (ValueError,RecursionError):
                raise ChatError('Invalid model JSON') from None
            if type(action) is not dict:
                raise ChatError('Invalid model action')
            if set(action) in ({'answer'}, {'answer','basis'}) and isinstance(action['answer'],str) and action['answer'].strip():
                basis = action.get('basis', 'evidence')
                if basis not in ('general', 'evidence'):
                    raise ChatError('Invalid answer basis')
                if basis == 'evidence' and not packets and not (previous and previous['evidence']):
                    raise ChatError('Answer lacked requested evidence')
                answer=action['answer']
                if len(answer.encode())>4000:
                    raise ChatError('Answer exceeds session budget')
                # Retain fresh evidence, or carry the previous evidence when reused.
                # At most two packets, prioritized by recency; no growing history.
                retained=( (previous['evidence'] if previous else []) + packets )[-2:]
                self._previous={'question':question,'answer':answer,'evidence':retained}
                self._check(revision)
                self._attachments = tuple(pending) if basis == "evidence" else ()
                return answer
            if set(action)!={'request'} or i==2:
                raise ChatError('Invalid action or retrieval limit reached')
            try:
                key=encode(action['request'])
                if key in requests:
                    raise ValueError('Repeated request')
                requests.add(key)
                packet=self._protocol.request(action['request'], attachment_sink=pending.append)
            except (ValueError,TypeError,KeyError,IndexError,OverflowError,RecursionError):
                raise ChatError('Rejected evidence request') from None
            packets.append(json.loads(packet))
            record['evidence_bytes']=len(packet.encode())
        raise ChatError('Call limit reached')
