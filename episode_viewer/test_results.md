# Episode Replay Viewer backend: test results

> Snapshot of the MVP (2026-11-26, 92 viewer tests). The v2 suite (257 tests: viewer, trace, graph
> endpoint, dump, context adapters, meta check, waterfall layout) and its walkthrough are in
> `work/reports/walkthrough_report.md`.

Run: 2026-11-26 09:16  |  repo HEAD 6960c49f (branch ami-hmas-semantic-fep); the working tree also holds other sessions' uncommitted changes
Python: Python 3.12.15, the ami-agents conda env's python.exe called directly (the conda wrapper is not on PATH in this shell)

## 1. Viewer tests: tests/unit/test_episode_viewer.py

    python -m pytest tests/unit/test_episode_viewer.py -v -o log_cli=false -p no:cacheprovider

    ============================= test session starts =============================
    platform win32 -- Python 3.12.15, pytest-9.1.1, pluggy-1.7.0 -- C:\Users\Vlad\miniconda3\envs\ami-agents\python.exe
    rootdir: C:\Users\Vlad\Desktop\llm-agents-for-ami
    configfile: pytest.ini
    plugins: anyio-4.15.1, langsmith-0.14.12, asyncio-1.4.0
    asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=None, asyncio_default_test_loop_scope=function
    collecting ... collected 92 items
    
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_decoding_block_is_told_by_its_signature[free-expected0] PASSED [  1%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_decoding_block_is_told_by_its_signature[trie1-expected1] PASSED [  2%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_decoding_block_is_told_by_its_signature[trie2-expected2] PASSED [  3%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_decoding_block_is_told_by_its_signature[genre1-expected3] PASSED [  4%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_decoding_block_is_told_by_its_signature[genre2-expected4] PASSED [  5%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_decoding_block_is_told_by_its_signature[xgr2-expected5] PASSED [  6%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_an_unknown_option_or_a_non_object_block_is_unknown PASSED [  7%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-free-HB-FREE] PASSED [  8%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-None-HB-FREE] PASSED [  9%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-iri_trie-HB-TRIE1] PASSED [ 10%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-iri_trie_v2-HB-TRIE2] PASSED [ 11%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-genre-HB-GENRE1] PASSED [ 13%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-genre_v2-HB-GENRE2] PASSED [ 14%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-xgrammar_v2-HB-XGR2] PASSED [ 15%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[simuhome-free-SH-FREE] PASSED [ 16%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[simuhome-iri_trie_v2-SH-TRIE2] PASSED [ 17%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[homebench-beam_v9-unknown] PASSED [ 18%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_run_is_told_by_its_decoding_axis[other-free-unknown] PASSED [ 19%]
    tests/unit/test_episode_viewer.py::TestFamilies::test_a_missing_run_json_is_unknown_and_repair_is_read_from_it PASSED [ 20%]
    tests/unit/test_episode_viewer.py::TestIndex::test_runs_are_structured_or_raw_with_a_reason PASSED [ 21%]
    tests/unit/test_episode_viewer.py::TestIndex::test_counts_come_from_the_files_not_from_run_json PASSED [ 22%]
    tests/unit/test_episode_viewer.py::TestIndex::test_the_headline_is_the_all_all_row_and_never_a_sum PASSED [ 23%]
    tests/unit/test_episode_viewer.py::TestIndex::test_copies_and_reruns_are_marked_and_copies_can_be_hidden PASSED [ 25%]
    tests/unit/test_episode_viewer.py::TestIndex::test_a_run_name_cannot_leave_its_root PASSED [ 26%]
    tests/unit/test_episode_viewer.py::TestEpisodeList::test_each_filter_selects_its_episodes PASSED [ 27%]
    tests/unit/test_episode_viewer.py::TestEpisodeList::test_an_unscored_episode_has_no_score_but_is_listed_and_a_bad_eval_is_reported PASSED [ 28%]
    tests/unit/test_episode_viewer.py::TestEpisodeList::test_paging_and_facets_count_the_filtered_set PASSED [ 29%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[free-homebench-HB-FREE-free-False-False] PASSED [ 30%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[trie1-homebench-HB-TRIE1-iri_trie-False-False] PASSED [ 31%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[trie2-homebench-HB-TRIE2-iri_trie-True-True] PASSED [ 32%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[genre1-homebench-HB-GENRE1-genre-False-True] PASSED [ 33%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[genre2-homebench-HB-GENRE2-genre-False-True] PASSED [ 34%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[xgr2-homebench-HB-XGR2-xgrammar-False-True] PASSED [ 35%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[free-simuhome-SH-FREE-free-False-False] PASSED [ 36%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_record_of_each_family_becomes_complete_step_views[trie2-simuhome-SH-TRIE2-iri_trie-True-True] PASSED [ 38%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_the_context_step_comes_before_its_structuring_step PASSED [ 39%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_the_observation_is_given_parsed_and_meter_seconds_are_matched_by_text PASSED [ 40%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_trie_v2_shows_the_free_reply_the_final_reply_and_their_diff PASSED [ 41%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_trie_v1_has_interventions_but_no_events PASSED [ 42%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_genre_and_xgrammar_diff_free_against_constrained_and_keep_their_stats PASSED [ 43%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_a_repair_run_is_marked_from_run_json PASSED [ 44%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_goal_keys_are_not_assumed_to_be_g_numbers PASSED [ 45%]
    tests/unit/test_episode_viewer.py::TestNormalisation::test_the_header_and_evaluation_come_from_the_record_and_the_eval PASSED [ 46%]
    tests/unit/test_episode_viewer.py::TestFallbacks::test_an_unknown_decoding_option_renders_as_raw_json_for_that_structure_only PASSED [ 47%]
    tests/unit/test_episode_viewer.py::TestFallbacks::test_a_renderer_that_raises_falls_back_to_raw_json PASSED [ 48%]
    tests/unit/test_episode_viewer.py::TestFallbacks::test_a_null_structure_gives_no_goals_and_a_warning PASSED [ 50%]
    tests/unit/test_episode_viewer.py::TestFallbacks::test_a_record_without_steps_is_a_fallback_with_the_raw_record PASSED [ 51%]
    tests/unit/test_episode_viewer.py::TestFallbacks::test_a_zero_byte_record_is_reported_not_raised PASSED [ 52%]
    tests/unit/test_episode_viewer.py::TestFallbacks::test_a_run_outside_the_scope_opens_raw_whatever_its_records_look_like PASSED [ 53%]
    tests/unit/test_episode_viewer.py::TestFallbacks::test_an_unmatched_or_odd_step_still_gets_every_key PASSED [ 54%]
    tests/unit/test_episode_viewer.py::TestTrace::test_a_captured_run_yields_all_steps_and_all_calls_with_no_missing_field PASSED [ 55%]
    tests/unit/test_episode_viewer.py::TestTrace::test_the_initial_state_label_and_code_come_from_the_trace PASSED [ 56%]
    tests/unit/test_episode_viewer.py::TestTrace::test_prompts_are_stored_once_with_deltas_and_resolve_to_the_full_text PASSED [ 57%]
    tests/unit/test_episode_viewer.py::TestTrace::test_an_incomplete_trace_says_so PASSED [ 58%]
    tests/unit/test_episode_viewer.py::TestTrace::test_a_trace_of_another_schema_is_refused_and_reported PASSED [ 59%]
    tests/unit/test_episode_viewer.py::TestTrace::test_a_call_no_step_can_take_is_reported_not_dropped PASSED [ 60%]
    tests/unit/test_episode_viewer.py::TestTrace::test_the_free_arm_gets_its_single_structuring_call PASSED [ 61%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M1-4B-hb1_feasible_seed_1085] PASSED [ 63%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M1-4B.pv-trie-v2-hb1_feasible_seed_1085] PASSED [ 64%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M1-4B.pv-trie-v2-hb1_infeasible_seed_3034] PASSED [ 65%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M1-hb1_feasible_seed_3264] PASSED [ 66%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M1-hb1_feasible_seed_5095] PASSED [ 67%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_feasible_seed_2560] PASSED [ 68%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_feasible_seed_4333] PASSED [ 69%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_feasible_seed_4370] PASSED [ 70%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_feasible_seed_5698] PASSED [ 71%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_infeasible_seed_1424] PASSED [ 72%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_infeasible_seed_5212] PASSED [ 73%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_infeasible_seed_6657] PASSED [ 75%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb1_infeasible_seed_857] PASSED [ 76%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb2_feasible_seed_111] PASSED [ 77%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3-hb4_mixed_seed_383] PASSED [ 78%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3.pv-trie-v2-hb1_feasible_seed_2560] PASSED [ 79%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3.pv-trie-v2-hb1_infeasible_seed_6657] PASSED [ 80%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3.pv-trie-v2-hb2_feasible_seed_111] PASSED [ 81%]
    tests/unit/test_episode_viewer.py::TestRealCaptures::test_every_captured_episode_yields_all_steps_and_every_call[rerun.homebench.ecai.M3.pv-trie-v2-hb4_mixed_seed_383] PASSED [ 82%]
    tests/unit/test_episode_viewer.py::TestState::test_the_tree_orders_rooms_and_counts_devices_and_attributes PASSED [ 83%]
    tests/unit/test_episode_viewer.py::TestState::test_homebench_a_touched_device_change_is_the_agents_and_nothing_else_changes PASSED [ 84%]
    tests/unit/test_episode_viewer.py::TestState::test_a_failed_action_does_not_count_as_touching_the_device PASSED [ 85%]
    tests/unit/test_episode_viewer.py::TestState::test_simuhome_separates_drift_from_the_agents_change PASSED [ 86%]
    tests/unit/test_episode_viewer.py::TestState::test_devices_on_one_side_only_and_a_missing_state PASSED [ 88%]
    tests/unit/test_episode_viewer.py::TestInitialState::test_simuhome_is_rebuilt_from_the_benchmark PASSED [ 89%]
    tests/unit/test_episode_viewer.py::TestInitialState::test_a_missing_benchmark_is_reported_and_the_state_is_unavailable PASSED [ 90%]
    tests/unit/test_episode_viewer.py::TestInitialState::test_homebench_is_rebuilt_through_load_episode PASSED [ 91%]
    tests/unit/test_episode_viewer.py::TestServer::test_health_and_the_index PASSED [ 92%]
    tests/unit/test_episode_viewer.py::TestServer::test_the_episode_list_filters_over_http PASSED [ 93%]
    tests/unit/test_episode_viewer.py::TestServer::test_the_episode_view_is_served_with_its_calls_and_prompt_pool PASSED [ 94%]
    tests/unit/test_episode_viewer.py::TestServer::test_the_state_endpoint_gives_trees_a_diff_and_snapshots PASSED [ 95%]
    tests/unit/test_episode_viewer.py::TestServer::test_the_raw_endpoint_returns_a_file_or_its_parse_error PASSED [ 96%]
    tests/unit/test_episode_viewer.py::TestServer::test_unknown_things_are_404_and_names_cannot_traverse PASSED [ 97%]
    tests/unit/test_episode_viewer.py::TestServer::test_only_get_routes_exist PASSED [ 98%]
    tests/unit/test_episode_viewer.py::TestServer::test_reading_everything_writes_nothing PASSED [100%]
    
    ============================= 92 passed in 0.90s ==============================

Of the 92, TestRealCaptures (23 real captured episodes under tests/homebench/results/, git-ignored) and
TestInitialState::test_homebench_is_rebuilt_through_load_episode (the committed tests/homebench/ecai400
benchmark) read real data and skip on a machine without it; here none were skipped. The synthetic
fixtures cover all 8 shape families and always run.

## 2. Regression baseline: whole tests/unit

    python -m pytest tests/unit -q -o log_cli=false -p no:cacheprovider

    tests\unit\test_namespaces.py:227: in _hardcoded_iris
        tokens = list(tokenize.generate_tokens(io.StringIO(path.read_text()).readline))
                                                           ^^^^^^^^^^^^^^^^
    ..\..\miniconda3\envs\ami-agents\Lib\pathlib.py:1028: in read_text
        return f.read()
               ^^^^^^^^
    ..\..\miniconda3\envs\ami-agents\Lib\encodings\cp1252.py:23: in decode
        return codecs.charmap_decode(input,self.errors,decoding_table)[0]
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    E   UnicodeDecodeError: 'charmap' codec can't decode byte 0x90 in position 1026: character maps to <undefined>
    =========================== short test summary info ===========================
    FAILED tests/unit/test_homebench_data.py::TestGate::test_type_and_bucket_counts_match_the_plan
    FAILED tests/unit/test_homebench_data.py::TestGate::test_names_are_unique_stable_and_seeds_contiguous
    FAILED tests/unit/test_namespaces.py::TestNoHardcodedIris::test_no_module_spells_out_a_vocabulary_iri
    ===== 3 failed, 1968 passed, 5 skipped, 11 warnings in 143.72s (0:02:23) ======

The 3 failures are not caused by this change. The change adds episode_viewer/ and the test file and edits
no existing file; none of the 3 tests imports it:
- test_homebench_data.py::TestGate (2 tests): the dataset's type/bucket counts differ from the plan
  (e.g. multi5_normal 16 vs 14), about tests/homebench data, not the viewer.
- test_namespaces.py::TestNoHardcodedIris: UnicodeDecodeError (cp1252, byte 0x90) reading a source file
  under ami_agents/ with the Windows default encoding; it scans ami_agents/ and the integration adapters only.
I did not re-run them on a clean checkout (other sessions' uncommitted work is in this tree, so I did not stash).
