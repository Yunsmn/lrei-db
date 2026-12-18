# Defense design: tags, decoys, and tags + padding (for discussion)

Author: Younes (defender). Status: **padded tag groups are implemented and measured in #20
(experiment 05)**; the paper text is in #21. This page keeps the design discussion.

## 1. Who the attacker is, exactly

Our proposal only has the first attacker. I want to add the third.

| | Attacker | Sees | Can do |
|---|---|---|---|
| **A1** | stolen copy / backup (current plan) | every row and `pg_stats`, **once** | nothing, offline |
| **A2** | live observer (DBA, compromised server) | ciphertext counts **in real time**; maybe row-level changes | watch |
| **A3** | active user (**new**) | what A2 sees | **insert** rows through the app; maybe run searches |

**The A3 attack on DET:** insert a row with `MA`, watch which ciphertext count goes up by 1,
and now you know `MA`'s ciphertext. Repeat for every country (20 inserts) and every row is
decoded: **100%**.

## 2. How TAG_b works (what is merged in #9), with real values

Tags from `tests/vectors/tag_v1.json` (fixed test key), b = 2. Three inserts, `MA`, `MA`, `FR`:

| id | `country_ct` (AES-GCM, fresh nonce) | `country_tag` (first 2 bits of HMAC) |
|---|---|---|
| 1 | `9f3a…c1` | `00` |
| 2 | `41be…07` | `00` |
| 3 | `d20c…5e` | `00` |

- The ciphertext is different every time, so inserting `MA` and comparing ciphertexts gives nothing.
- The tag is many-to-one. With this key, tag `00` = {MA, FR, ES, NL, JP, NG}, `01` = {CN, IN, CA,
  SN, EG}, `02` = {US, TN}, `03` = {DE, IT, GB, BE, PT, BR, DZ}. Rows 1-3 look identical.
- A search for `MA` fetches every `00` row through the index; the client decrypts and keeps `MA`.

**A3 against TAG_b:** inserting `MA` reveals `MA`'s *tag*, which is shared. The best guess in
each tag is its most common country. With this key and our Zipf data, that recovers about
**43% of rows at b = 2 and 72% at b = 4** (against 100% for DET and 27.8% chance). This key is
better than average: over 300 random keys Youssef found about 51% and 79%, and experiment 05
measured 51% and 77% over 10 keys.

## 3. The decoy idea: keep every count equal

The rule: on an insert of country *a*, if a decoy row of *a* exists, replace it with the real row;
otherwise add the real row **plus one decoy for every other country**. An A3 who only sees
counts then sees either "nothing changed" or "every count +1", and neither tells them which
ciphertext is `MA`.

Where it breaks, if applied per country on DET:
1. **It hides how many, not which.** Under DET the A3 attacker still learns `MA`'s ciphertext by
   inserting, and every row with that ciphertext is `MA`, real or decoy. A real customer
   (known id, has orders) is decoded directly.
2. **Storage:** every country is padded to the most frequent one, so total rows ≈ K × top share ×
   N. On our Zipf data that's **5.6×**; with ~200 real countries and a 30% top country, ~60×.
3. **Row-level changes:** replacing a decoy is an UPDATE of one specific row. PostgreSQL's MVCC
   writes a new row version (new `xmin`, update counters, old tuple left in the page). An A2 who
   sees rows learns which row now holds the inserted value. Fix: every insert rewrites one row
   per group, so the visible pattern never depends on the value (K writes per insert).
4. **Probing:** "every count +1" only happens when the inserted value has no decoy left. Inserting
   `MA` repeatedly reveals how many `MA` decoys there were. **A rate limit on inserts helps here.**
5. **Searches:** if A3 can also search, the rows fetched reveal the value searched.
6. **Fake rows everywhere:** decoys must look real in every column and get filtered out of COUNT,
   SUM and JOINs on the client.

## 4. Proposal: pad the tag groups, not the countries

Same rule, at tag-group level: **every tag group keeps the same number of rows.**

- **Against A1:** all groups are equal, so a frequency attack on tags has nothing to rank.
- **Against A3 (count-level):** inserting `MA` no longer reveals `MA`'s group, so A3 drops to chance.
- **Storage:** groups already merge countries, so padding costs about **1.8× on average at
  b = 2, 2.3× with our test key** (estimates in #11), instead of 5.6×. It grows with b (about
  2.7× at b = 3 and 3.7× at b = 4 over random keys). Measured in experiment 05: 1.85× at b = 2.
- **Still not hidden (limitations):** row-level rewrites unless every insert touches one row per
  group, probing (rate limit), search patterns, decoys in aggregates.

## 5. Has this been done? Yes, mostly, but not inside a standard DBMS

I checked, and the pieces exist; the two closest papers are recent. **All entries still need
the usual check (authors, title, venue, year, and that the paper says this).** Items marked *
come from a summary of the paper, not its exact text.

| Paper | What it does | How close |
|---|---|---|
| Damiani, De Capitani di Vimercati, Jajodia, Paraboschi, Samarati. *Balancing confidentiality and efficiency in untrusted relational DBMSs.* ACM CCS 2003 | non-injective hash index: several values share an entry, client filters | the tag idea |
| Cui, Song, Asghar, Galbraith, Russello. *Privacy-preserving searchable databases with controllable leakage* (arXiv 1909.11624; extends P-McDb, IEEE CLOUD 2017) | groups values with a PRF (*the low *b* bits of a keyed hash), pads elements **within** each group to the same count; new dummies on insert | **tags + padding**, very close; custom C system, multi-cloud, DET with blinding |
| Han, Chakraborty, Goodrich, Mehrotra, Sharma. *Veil: a storage and communication efficient volume-hiding algorithm* (arXiv 2310.12491; *SIGMOD 2024) | maps keys to random equal-size buckets, pads with fake records; *an insert **replaces a fake record** in the bucket, else goes to a stash | **equal-size groups + my replace-a-decoy rule**; custom multimap, unkeyed hash*, no injection attacker |
| Papadimitriou et al. *Big Data Analytics over Encrypted Datasets with Seabed.* OSDI 2016 | pads DET columns with fake entries so frequencies are equal | per-value decoys |
| Vo, Yuan, Sun, Liu, Nepal, Wang. *ShieldDB: an encrypted document database with padding countermeasures.* IEEE TKDE 2021 | groups keywords by frequency, pads within groups; RocksDB | padding by groups, documents not SQL |
| Abdelraheem, Andersson, Gehrmann. *Searchable encrypted relational databases: risks and countermeasures.* DPM 2017 | **record-injection** attacks on encrypted relational DBs | **our A3 attacker** |
| Grubbs, Ristenpart, Shmatikov. *Why your encrypted database is not secure.* HotOS 2017 | logs, caches and row-level changes leak far more than a snapshot | our A2 and the row-level crack |

**What is ours, then:**
- running it **inside PostgreSQL** (B-tree on the tag, planner, buffer pool, MVCC) and measuring
  the leakage / lookup cost / storage trade-off as *b* varies;
- the **`pg_stats` leak**: the planner's own statistics hand A1 the histogram without a scan;
- the **count-level insert attacker** (A3) against DET, TAG_b and padded TAG_b, and the
  MVCC row-version crack against decoy replacement;
- **group-level padding with keyed tags** plus decoy replacement on insert, as *our variant* of
  Cui et al. and Veil. We must not call it new; we call it "implemented and measured in PostgreSQL".

## 6. Questions for you

1. **@malekawlaqi:** do we add A3 (insert attacker, count-level) to the attacker section, and can
   experiment 03 measure it for DET and TAG_b (insert one row per country, then guess the most
   common country per tag)?
2. **@Youssef-AOUZAH:** can the benchmark report the storage cost of padded groups (rows and bytes
   vs. b), even if only computed from the data without building the decoy table?
3. **Both:** padded TAG_b as a **stretch** we implement tonight, or as **design + limitations
   only** in the paper? My view: design + limitations only, unless 03 and the benchmark land
   tonight.
4. **@Youssef-AOUZAH:** can you verify the references in section 5 the same way you did for the
   proposal? The two closest (Cui et al., Veil) must be cited in related work.
