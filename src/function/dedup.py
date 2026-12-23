'''
This is a module for deduplication functions. 
It includes functions to:
- normalize_sentence for further comparison
- find the longest common prefix between two sentences
- calculate similarity ratio between two sentences
- check if a sentence is substantial (not too short or just symbols)
- determine if a new sentence is a better version of an old one
'''

import os
import re
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache

from function.transformation import word_to_number

# The same sentences are compared again at every poll, so the results of the
# pure functions below are cached. The sizes cover far more than the sentences
# on screen plus the saved ones, and keep memory bounded in long recordings.


@lru_cache(maxsize=8192)
def _normalize(s: str) -> str:
    s = s.strip()
    # space
    s = re.sub(r'\s+', ' ', s)
    # @email.com -> at email dot com
    s = re.sub(r'(\w+)@(\w+)\.(\w+)', r'\1 at \2 dot \3', s)
    # .com .cn -> dot com dot cn dash
    s = re.sub(r'\.(com|cn|net|org|io|gov)', r' dot \1', s)
    # @ -> at
    s = re.sub('@', ' at ', s)
    # lower letter
    s = s.lower()
    # "twenty twenty six" -> "2026"
    s = word_to_number(s)
    # symbol
    s = re.sub(r'\s+([.,!?])', r'\1', s)
    return s


@lru_cache(maxsize=8192)
def _char_counts(s: str) -> Counter:
    return Counter(s)


@lru_cache(maxsize=65536)
def _ratio_at_least(a: str, b: str, threshold: float) -> bool:
    '''
    SequenceMatcher(None, a, b).ratio() >= threshold, for normalized sentences.

    ratio() is 2 * matching characters / total characters. The characters two
    strings have in common, in any order, are an upper limit for that, and much
    cheaper to count, so most pairs are ruled out without running the matcher.
    '''
    total = len(a) + len(b)
    if total:
        counts_a, counts_b = _char_counts(a), _char_counts(b)
        common = sum(min(n, counts_b[ch]) for ch, n in counts_a.items() if ch in counts_b)
        if 2.0 * common / total < threshold:
            return False
    return SequenceMatcher(None, a, b).ratio() >= threshold


class Deduplicator:
    def __init__(self):
        pass

    def longest_common_prefix(self,a: str, b: str) -> int:
        i = 0
        max_len = min(len(a), len(b))
        while i < max_len and a[i] == b[i]:
            i += 1
        return i

    def normalize_sentence(self, s: str) -> str:
        return _normalize(s)

    def similarity_ratio(self, s1: str, s2: str) -> float:
        """calculate the similarity"""
        norm1 = self.normalize_sentence(s1)
        norm2 = self.normalize_sentence(s2)
        return SequenceMatcher(None, norm1, norm2).ratio()

    def is_similar(self, s1: str, s2: str, threshold: float) -> bool:
        """Same as similarity_ratio(s1, s2) >= threshold, but much faster."""
        a, b = _normalize(s1), _normalize(s2)
        # different lengths alone often rule a pair out (see _ratio_at_least)
        if a and b and 2.0 * min(len(a), len(b)) / (len(a) + len(b)) < threshold:
            return False
        return _ratio_at_least(a, b, threshold)

    def is_substantial_sentence(self, s: str) -> bool:
        s = s.strip()
        if len(s) <= 3:  
            return False
        
        # for Chinese, allow some common particles but not too short
        if re.search(r'^[^\u4e00-\u9fff]*$', s):
            return len(s) >= 15 or bool(re.search(r'[，。！；？.,!;?]', s))
        # filter
        words = s.lower().strip('.!?').split()
        if (len(words) <= 2 and words[0] in ['but', 'and', 'so', 'or', 'basically']) or (len(s) <= 10 and re.match(r'^(但是|而且|所以|或者|基本上|然后|接着|因此|于是|不过)', s)):
            return False
        return True

    def comparable(self, s: str) -> str:
        '''Normalized sentence without its final punctuation, for containment checks.'''
        return self.normalize_sentence(s).rstrip('.!?。！？')

    def is_continuation(self, new_sentence: str, old_sentence: str) -> bool:
        '''True if new_sentence is old_sentence followed by more words.'''
        new_core = self.comparable(new_sentence)
        old_core = self.comparable(old_sentence)
        if not old_core or len(new_core) <= len(old_core) or not new_core.startswith(old_core):
            return False
        # must continue at a word boundary: "last" -> "last quarter", not "last" -> "lasting"
        next_char = new_core[len(old_core)]
        return next_char in ' ,，' or bool(re.match(r'[一-鿿]', next_char))

    def is_better_version(self, new_sentence: str, old_sentence: str) -> bool:
        # core: new is better
        new_s=new_sentence.strip()
        old_s=old_sentence.strip()

        # a continuation of the old sentence, e.g. Live Captions first shows
        # "... last." and then "... last quarter."; checked before the
        # similarity test because one extra word is > 0.95 similar in long sentences
        if self.is_continuation(new_s, old_s):
            return True

        # if they are almost the same, consider them as equal and not replace
        if self.is_similar(new_s, old_s, 0.95):
            return False    

        # zero point two → 0.2 
        new_num_count = len(re.findall(r'\d+\.?\d*', new_s))
        old_num_count = len(re.findall(r'\d+\.?\d*', old_s))
        if new_num_count > old_num_count:
            return True
        
        # more words
        new_words = len(re.findall(r'\b\w+\b', new_s))
        old_words = len(re.findall(r'\b\w+\b', old_s))
        if new_words > old_words + 2:
            return True
        
        # more details
        if len(new_s) > len(old_s) *1.2:
            return True
        
        # more punctuation
        new_punct = len(re.findall(r'[，。！？.,!?]', new_s))   
        old_punct = len(re.findall(r'[，。！？.,!?]', old_s))
        if new_punct > old_punct:
            return True
        
        return False   

    def cleanup_file(self, filename: str):
        try:
            if not os.path.exists(filename):
                return
            
            with open(filename, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            if not lines:
                return

            def extract(line: str) -> tuple[str, str]:
                """split to timestamp and sentence, also remove [UPDATED] tag if exists"""
                match = re.match(r'(\[\d{2}:\d{2}:\d{2}\])\s*(.*)', line.strip())
                if match:
                    return match.group(1), match.group(2).replace('[UPDATED]', '').strip()
                return '', line.replace('[UPDATED]', '').strip()

            # === Pass 1: group adjacent similar sentences ===
            pass1: list[str] = []
            i = 0
            while i < len(lines):
                current_line = lines[i].strip()
                if not current_line:
                    i += 1
                    continue
                
                _, current_sentence = extract(current_line)
                group = [current_line]
                j = i + 1

                while j < len(lines):
                    next_line = lines[j].strip()
                    if not next_line:
                        j += 1
                        continue
                    _, next_sentence = extract(next_line)
                    if self.is_similar(current_sentence, next_sentence, 0.92): 
                        group.append(next_line)
                        j += 1
                    else:
                        break

                best = group[0]
                for candidate in group[1:]:
                    _, clean_cand = extract(candidate)
                    _, clean_best = extract(best)
                    if self.is_better_version(clean_cand, clean_best):
                        best = candidate

                _, best_sentence = extract(best)
                pass1.append(f"{extract(best)[0]} {best_sentence}\n".strip() + '\n')
                i = j

            # === Pass 2: subset  ===
            pass2: list[str] = []
            for idx,line in enumerate(pass1):
                _, sentence = extract(line)
                
                # subset judgement
                is_subset = False
                start_idx=max(0, idx-3)  # check the previous 3 sentences for superset
                end_idx = min(idx+3, len(pass1))  # check the following 3 sentences for subset
                for future_idx in range(start_idx, end_idx):
                    future_line = pass1[future_idx]
                    _, future_sentence = extract(future_line)
                    if len(sentence) >= len(future_sentence):
                        continue  # long sentence can't be subset of shorter one
                    
                    # compare case-insensitively with numbers normalized, so that
                    # "The meeting ..." is found inside "Today the meeting ..."
                    clean_sent = self.comparable(sentence)
                    clean_future = self.comparable(future_sentence)
                    if len(clean_sent) >= len(clean_future):
                        continue
                    
                    if len(clean_sent) == 0: # empty after stripping, skip subset check and let it be removed by non-substantial filter
                        continue 
                    # prefix check
                    prefix_len = self.longest_common_prefix(clean_sent, clean_future)
                    is_prefix = prefix_len / len(clean_sent) >= 0.95
                    # suffix check
                    is_suffix = clean_future.endswith(clean_sent) or clean_sent in clean_future
                    if is_prefix or is_suffix:
                        is_subset = True
                        print(f"[CLEANUP-P2] Removed subset: '{sentence}' is subset of '{future_sentence}'")
                        break
                
                if not is_subset:
                    pass2.append(line)

            # === Pass 3: globally deduplicate ===
            pass3: list[str] = []
            for line in pass2:
                _, sentence = extract(line)
                is_dup = False
                for idx, kept_line in enumerate(pass3):
                    _, kept_sentence = extract(kept_line)
                    if self.is_similar(sentence, kept_sentence, 0.92):
                        if self.is_better_version(sentence, kept_sentence):
                            pass3[idx] = line  
                            print(f"[CLEANUP-P3] Replaced:\n  OLD: {kept_sentence}\n  NEW: {sentence}")
                        is_dup = True
                        break
                if not is_dup:
                    pass3.append(line)

            with open(filename, 'w', encoding='utf-8') as f:
                f.writelines(pass3)
            
            print(f"\n[CLEANUP] File cleaned: {filename}")
            print(f"  Original lines    : {len(lines)}")
            print(f"  After P1 (group)  : {len(pass1)}")
            print(f"  After P2 (subset) : {len(pass2)}")
            print(f"  After P3 (global) : {len(pass3)}")
            print(f"  Total removed     : {len(lines) - len(pass3)}")

        except Exception as e:
            print(f"[CLEANUP ERROR] {e}")




