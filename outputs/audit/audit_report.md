# OULAD Feasibility Audit (auto-generated, revision 2)

All numbers were computed from the CSV files supplied; nothing is hard-coded.

## Heuristic indicator: **FEASIBLE_FOR_PHASE_2** (not an automatic decision)

- No heuristic indicator raised.

_These thresholds are heuristic indicators, not statistical standards and not automatic rejection rules. The label only says whether any indicator was raised. Read the evidence tables and limitations, then decide. Never manufacture sequences or infer dropout labels to pass the audit._


## Evidence and limitations

### What the data actually supports
- Learners analysed: 28785 of 28785 (0 quarantined for conflicting duplicate records).
- Learners with 2+ distinct modules: 2479; with a start-ordered pair (L1+): 1469; strict L2: 643; registered-after-prior-end L3: 368.
- Concurrent-only multi-module learners: 1010 (not sequences).
- Repeat attempts: 1259 learners; first outcome differs from last in 759 of 1271 repeated learner-modules.

### Limitations (always apply, whatever the numbers)
- Exact calendar start dates are undisclosed. Registration order across different presentations CANNOT be reconstructed; only presentation start order is known.
- Within one presentation, date_registration is comparable, but registration order is not study order for concurrent modules.
- Completion dates are not recorded for Pass/Fail/Distinction. Levels L2/L3 are conservative INFERENCES from scheduled length and month-level start facts (assumed lower bounds: 335 days per two steps, 90 per single step). See the sensitivity table.
- Only seven modules exist, so the catalogue of possible sequences is small by construction.
- A step's outcome is the FIRST-attempt outcome; later attempts are reported separately and do not create new steps.
- Missing outcomes are 'unknown', never dropout. Fail is not Withdrawn.
- L3 compares registration for the later module with the earlier module's SCHEDULED end (Pass/Fail/Distinction) or FORMAL withdrawal date (Withdrawn). Actual completion dates and result-release dates are not in OULAD, so L3 does not show the earlier result was known at registration. See level_by_end_basis_and_outcome.
- Only 4 presentation start periods exist. The longest chain in which EVERY step is L2+ can have at most 2 modules, so longer all-strict sequences cannot exist by construction.
- L3 only exists for learners who enrolled in a later module (survivorship); learners whose first attempt predates the data window are left-censored.
- A claim of 'registered for B after A's scheduled end / exit' is supported only at L3; L2 supports 'scheduled to follow'. Phase 2 must state which level it uses.

## Measurements

| Measurement | Value |
|---|---|
| 1_total_enrolment_records | 32593 |
| 2_total_unique_learners | 28785 |
| 2b_quarantined_learners_excluded_below | 0 |
| 3_learners_2plus_distinct_modules | 2479 |
| 4_learners_3plus_distinct_modules | 20 |
| 5_learners_4plus_distinct_modules | 0 |
| 6_learners_multiple_presentations | 2589 |
| 7a_learners_with_repeat_attempt_same_module | 1259 |
| 7b_repeat_enrolment_rows_beyond_first | 1309 |
| 7c_rows_with_num_of_prev_attempts_gt0 | 4172 |
| 7d_learner_modules_first_observed_row_has_prev_attempts_gt0 | 2863 |
| 7e_learner_modules_repeat_interleaved_with_other_module | 20 |
| 7f_repeat_learner_modules_total | 1271 |
| 7g_repeat_learner_modules_first_ne_last_outcome | 759 |
| 7h_repeat_learner_modules_first_not_completed_later_completed | 355 |
| 8a_learners_with_strict_sequential_pair | 643 |
| 8b_learners_with_only_ambiguous_adjacent_order | 826 |
| 8c_learners_with_concurrent_pair | 1021 |
| 8d_multi_module_learners_with_only_concurrent_pairs | 1010 |
| 8e_learners_with_pair_registered_after_prior_end_L3 | 368 |
| 8f_strict_pairs_with_unknown_registration_lead | 0 |
| 8g_learners_with_any_start_ordered_pair_L1plus | 1469 |
| 9_learners_with_a_completed_module | 14581 |
| 10_learners_with_a_withdrawn_module | 9155 |
| 11_eligible_histories_strict_and_known_outcomes | 643 |
| max_module_presentation_length_days | 269 |
| min_module_presentation_length_days | 234 |
| distinct_presentation_start_periods | 4 |
| max_possible_chain_length_all_steps_L2plus | 2 |
| assumption_two_step_days_lower_bound | 335 |
| assumption_one_step_days_lower_bound | 90 |
| strict_gap_assumption_holds | True |
| 12a_strict_ordered_pairs_with_support>=min | 5 |
| 12b_strict_3chains_with_support>=min | 0 |
| 12c_level3_ordered_pairs_with_support>=min | 5 |
| 12d_level3_3chains_with_support>=min | 0 |
| min_support_count_used | 10 |

## Data-quality and duplicate checks

| Check | Value |
|---|---|
| info_rows | 32593 |
| info_duplicate_keys | 0 |
| info_exact_duplicate_rows | 0 |
| info_keys_with_multiple_rows | 0 |
| info_conflicting_keys | 0 |
| info_relevant_conflicting_keys | 0 |
| reg_rows | 32593 |
| reg_duplicate_keys | 0 |
| reg_exact_duplicate_rows | 0 |
| reg_keys_with_multiple_rows | 0 |
| reg_conflicting_keys | 0 |
| reg_relevant_conflicting_keys | 0 |
| courses_duplicate_keys | 0 |
| in_info_only | 0 |
| in_registration_only | 0 |
| enrolments_without_course_length | 0 |
| missing_final_result | 0 |
| unrecognised_final_result | 0 |
| missing_date_registration | 45 |
| withdrawn_without_unregistration_date | 93 |
| non_withdrawn_with_unregistration_date | 9 |
| quarantined_learners | 0 |
| quarantined_enrolments | 0 |
| conflicting_keys_total | 0 |

## duplicate_conflicts

_empty_

## modules_per_learner

| distinct_modules | learners |
|---|---|
| 1 | 26306 |
| 2 | 2459 |
| 3 | 20 |

## outcome_distribution

| final_result | enrolments |
|---|---|
| Pass | 12361 |
| Withdrawn | 10156 |
| Fail | 7052 |
| Distinction | 3024 |

## course_lengths

| code_module | code_presentation | module_presentation_length |
|---|---|---|
| AAA | 2013J | 268 |
| AAA | 2014J | 269 |
| BBB | 2013B | 240 |
| BBB | 2013J | 268 |
| BBB | 2014B | 234 |
| BBB | 2014J | 262 |
| CCC | 2014B | 241 |
| CCC | 2014J | 269 |
| DDD | 2013B | 240 |
| DDD | 2013J | 261 |
| DDD | 2014B | 241 |
| DDD | 2014J | 262 |
| EEE | 2013J | 268 |
| EEE | 2014B | 241 |
| EEE | 2014J | 269 |
| FFF | 2013B | 240 |
| FFF | 2013J | 268 |
| FFF | 2014B | 241 |
| FFF | 2014J | 269 |
| GGG | 2013J | 261 |
| GGG | 2014B | 241 |
| GGG | 2014J | 269 |

## length_vs_start_gap_bound

| key_gap | min_start_gap_days_used | module_presentations_with_length_below_bound | module_presentations_total |
|---|---|---|---|
| 1 | 90 | 0 | 22 |
| 2 | 335 | 22 | 22 |
| 3 | 425 | 22 | 22 |
| 4 | 670 | 22 | 22 |

## chronology_evidence_levels

| evidence_level | module_pairs |
|---|---|
| L0 concurrent | 1027 |
| L1 ordered, not separated | 842 |
| L3 registered after prior end | 374 |
| L2 strict (scheduled end before next start) | 276 |

## level_by_end_basis_and_outcome

| level | from_end_basis | from_outcome | module_pairs | learners |
|---|---|---|---|---|
| 2 | formal_withdrawal_date | withdrawn | 6 | 6 |
| 2 | scheduled_end | completed | 256 | 256 |
| 2 | scheduled_end | failed | 14 | 14 |
| 3 | formal_withdrawal_date | withdrawn | 66 | 62 |
| 3 | scheduled_end | completed | 273 | 272 |
| 3 | scheduled_end | failed | 35 | 34 |

## relationship_counts

| relation | module_pairs |
|---|---|
| concurrent | 1027 |
| ordered_adjacent | 842 |
| strict_sequential | 650 |

## concurrent_registration_order

| registration_day_comparison | concurrent_pairs |
|---|---|
| same_day | 692 |
| different_day | 332 |
| unknown | 3 |

## sensitivity_start_gap_assumption

| two_step_days_lower_bound | learners_level2 | learners_level3 |
|---|---|---|
| 300 | 643 | 249 |
| 335 | 643 | 368 |
| 365 | 643 | 461 |

## registration_offsets_by_presentation

| code_presentation | n_with_date | min | median | max | n_missing |
|---|---|---|---|---|---|
| 2013B | 4676 | -310.0 | -50.0 | 167.0 | 8 |
| 2013J | 8835 | -205.0 | -60.0 | 101.0 | 10 |
| 2014B | 7786 | -322.0 | -54.0 | 82.0 | 18 |
| 2014J | 11251 | -163.0 | -57.0 | 110.0 | 9 |

## repeat_attempt_outcome_transitions

| first_final_result | last_final_result | learner_modules |
|---|---|---|
| Withdrawn | Withdrawn | 460 |
| Withdrawn | Fail | 375 |
| Withdrawn | Pass | 281 |
| Fail | Fail | 52 |
| Withdrawn | Distinction | 40 |
| Fail | Pass | 33 |
| Fail | Withdrawn | 24 |
| Pass | Withdrawn | 5 |
| Fail | Distinction | 1 |

## repeat_first_vs_later_distribution

| outcome_class | first_attempt | later_attempts |
|---|---|---|
| completed | 5 | 355 |
| failed | 110 | 427 |
| withdrawn | 1156 | 527 |

## strict_ordered_pairs

| from_module | to_module | learners | learners_level3 | support_of_strict_learners | meets_min_support |
|---|---|---|---|---|---|
| DDD | CCC | 272 | 129 | 0.423 | True |
| FFF | CCC | 151 | 89 | 0.2348 | True |
| EEE | CCC | 122 | 75 | 0.1897 | True |
| GGG | BBB | 40 | 25 | 0.0622 | True |
| DDD | FFF | 12 | 12 | 0.0187 | True |
| DDD | EEE | 9 | 8 | 0.014 | False |
| EEE | FFF | 8 | 5 | 0.0124 | False |
| FFF | EEE | 8 | 7 | 0.0124 | False |
| FFF | DDD | 6 | 5 | 0.0093 | False |
| EEE | DDD | 5 | 4 | 0.0078 | False |
| BBB | DDD | 4 | 3 | 0.0062 | False |
| GGG | FFF | 3 | 3 | 0.0047 | False |
| DDD | BBB | 3 | 3 | 0.0047 | False |
| GGG | DDD | 2 | 2 | 0.0031 | False |
| BBB | CCC | 1 | 1 | 0.0016 | False |
| BBB | FFF | 1 | 1 | 0.0016 | False |
| BBB | GGG | 1 | 1 | 0.0016 | False |
| FFF | AAA | 1 | 0 | 0.0016 | False |
| FFF | GGG | 1 | 1 | 0.0016 | False |

## strict_3chains

_empty_