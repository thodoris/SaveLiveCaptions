'''
A simulated Live Captions text, for tests of the capture pipeline.

It imitates what the pipeline has to cope with: words appear one by one, a
sentence is first shown in a draft form and rewritten a moment after it ends,
and old sentences drop off the top once the text gets long.
'''
import math

START = 1_767_225_600.0  # an arbitrary fixed epoch time


def caption_stream(sentences, words_per_second=3.0, poll=0.25, revise_after=1.5,
                   max_chars=400, silence_before=1.0, silence_after=4.0,
                   unfinished_tail="", start=START):
    '''
    Return [(time, text)] for each poll.

    sentences: items are either a final sentence, or (draft, final) when Live
    Captions first shows draft and revises it revise_after seconds after the
    sentence ends. Each sentence ends with its own punctuation.
    unfinished_tail: words still being spoken (no final punctuation) when the
    recording stops.
    '''
    drafts = [s[0] if isinstance(s, tuple) else s for s in sentences]
    finals = [s[1] if isinstance(s, tuple) else s for s in sentences]
    word_lists = [d.split() for d in drafts]
    tail_words = unfinished_tail.split()

    ends = []  # word clock position at which each sentence is complete
    total = 0
    for w in word_lists:
        total += len(w)
        ends.append(total)
    spoken_total = total + len(tail_words)
    speech_time = spoken_total / words_per_second
    duration = silence_before + speech_time + silence_after

    polls = []
    for k in range(int(math.ceil(duration / poll)) + 1):
        t = k * poll
        spoken = max(0, min(spoken_total, int((t - silence_before) * words_per_second)))
        shown = []
        for i, end in enumerate(ends):
            begin = end - len(word_lists[i])
            if spoken >= end:
                done_at = silence_before + end / words_per_second
                shown.append(finals[i] if t >= done_at + revise_after else drafts[i])
            elif spoken > begin:
                shown.append(" ".join(word_lists[i][:spoken - begin]))
                break
        if spoken > total:
            shown.append(" ".join(tail_words[:spoken - total]))

        # the top of the text scrolls away, a whole sentence at a time
        while len(shown) > 1 and len(" ".join(shown)) > max_chars:
            shown.pop(0)
        polls.append((start + t, " ".join(shown)))
    return polls


# Live Captions corrects a misheard word a moment later
WORD_FIX = ("We hired twelve engineers and to designers.",
            "We hired twelve engineers and two designers.")

MEETING = [
    "Good morning everyone, thanks for joining the weekly review.",
    ("Revenue grew by three point five percent last.",
     "Revenue grew by three point five percent last quarter."),
    "The new office opens in March, as planned.",
    WORD_FIX,
    "Customer churn went down for the third month in a row.",
    "Let's look at the budget for twenty twenty six next.",
    ("Marketing asked for more money for the trade show",
     "Marketing asked for more money for the trade show in Berlin."),
    "Any questions before we move on?",
]
