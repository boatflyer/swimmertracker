# Feature acceptance matrix

This matrix maps every logic contract in `docs/features.md` to tests that prove an observable result. Primary proofs use the real Flask app, SQLite, generated exports, or Playwright. Helper-level tests are supporting evidence only.

| ID | Feature contract | Primary acceptance proof |
| --- | --- | --- |
| F01 | Choose an access path or registration club | `tests/test_webapp.py::WebAppTests::test_public_homepage_shows_auth_gateway_without_club_table`; `tests/test_entry_pages.py::test_global_login_authenticates_then_selects_a_matching_club`; `tests/test_browser_workflows.py::test_login_password_toggle_survives_dynamic_navigation_and_csp` |
| F02 | Create and verify a coach account | `tests/test_webapp.py::WebAppTests::test_signup_sends_verification_email_and_link_grants_readonly`; `tests/test_webapp.py::WebAppTests::test_coach_signup_enforces_email_domain`; `tests/test_browser_workflows.py::test_login_password_toggle_survives_dynamic_navigation_and_csp` |
| F03 | Sign in and sign out | `tests/test_entry_pages.py::test_global_login_authenticates_then_selects_a_matching_club`; `tests/test_webapp.py::WebAppTests::test_auth_errors_preserve_email_and_explain_club_context`; `tests/test_browser_workflows.py::test_login_password_toggle_survives_dynamic_navigation_and_csp`; `tests/test_feature_acceptance.py::FeatureAcceptanceTests::test_logout_ends_coach_access` |
| F04 | Reset a forgotten password | `tests/test_webapp.py::WebAppTests::test_password_reset_email_is_single_use_and_changes_password`; `tests/test_webapp.py::WebAppTests::test_password_reset_response_does_not_reveal_unknown_or_unverified_accounts` |
| F05 | Navigate the club workspace | `tests/test_webapp.py::WebAppTests::test_visible_coach_navigation_links_resolve_inside_the_club`; `tests/test_browser_workflows.py::test_mobile_navigation_keeps_focus_and_club_context`; `tests/test_browser_workflows.py::test_switching_team_result_views_resets_page_filters` |
| F06 | View the club dashboard | `tests/test_webapp.py::WebAppTests::test_coach_dashboard_is_the_club_landing_page`; `tests/test_webapp.py::WebAppTests::test_dashboard_and_roster_share_the_current_roster_and_upcoming_season` |
| F07 | Set up a course-season roster | `tests/test_time_utils.py::TimeUtilityTests::test_course_season_is_the_canonical_roster_and_competition_period`; `tests/test_browser_workflows.py::test_home_and_season_setup_are_boxed_and_interactive`; `tests/test_seasonal_roster.py::SeasonalRosterTests::test_setup_rolls_back_profiles_and_memberships_on_identity_conflict` |
| F08 | Edit the configured current roster | `tests/test_browser_workflows.py::test_edit_season_has_large_filtered_preview_and_correction_upload`; `tests/test_seasonal_roster.py::SeasonalRosterTests::test_roster_correction_restores_matching_archived_swimmers` |
| F09 | Browse and filter a roster | `tests/test_browser_workflows.py::test_roster_table_filters_continuous_scroll_and_bulk_confirmation`; `tests/test_webapp.py::WebAppTests::test_coach_age_group_controls_always_show_the_canonical_list` |
| F10 | Add or edit a swimmer manually | `tests/test_webapp.py::WebAppTests::test_roster_supports_manual_swimmer_creation_and_editing`; `tests/test_browser_workflows.py::test_mobile_meet_and_roster_interactions` |
| F11 | Import swimmers from the Roster page | `tests/test_browser_workflows.py::test_roster_page_upload_posts_to_registered_import_route`; `tests/test_webapp.py::WebAppTests::test_roster_import_updates_name_for_same_usa_id_without_conflict`; `tests/test_webapp.py::WebAppTests::test_roster_import_same_id_still_rejects_dob_or_gender_conflict`; `tests/test_webapp.py::WebAppTests::test_roster_import_rejects_missing_usa_id` |
| F12 | Remove swimmers from the current roster | `tests/test_seasonal_roster.py::SeasonalRosterTests::test_remove_swimmer_changes_only_current_roster_membership_and_can_be_readded`; `tests/test_browser_workflows.py::test_roster_table_filters_continuous_scroll_and_bulk_confirmation` |
| F13 | Review and restore archived swimmers | `tests/test_webapp.py::WebAppTests::test_archive_is_owner_only_and_restores_preserved_history`; `tests/test_seasonal_roster.py::SeasonalRosterTests::test_roster_correction_restores_matching_archived_swimmers` |
| F14 | Plan, edit, and delete a meet | `tests/test_webapp.py::WebAppTests::test_planned_meet_details_and_entry_paths`; `tests/test_browser_workflows.py::test_successful_meet_edit_clears_edit_intent_but_validation_keeps_it`; `tests/test_import_lifecycle_edges.py::test_deleted_saved_review_does_not_claim_results_are_still_saved`; `tests/test_import_lifecycle_edges.py::test_confirmation_rejects_a_meet_deleted_while_review_was_open` |
| F15 | Use the full course event catalog | `tests/test_webapp.py::WebAppTests::test_full_event_catalog_filters_hidden_entries_blank_courses_and_csv_attendance`; `tests/test_browser_workflows.py::test_meet_entries_use_full_course_catalog_without_program_editor` |
| F16 | Build and save meet entries | `tests/test_webapp.py::WebAppTests::test_linked_hy3_import_populates_past_meet_entries_without_duplicates`; `tests/test_browser_workflows.py::test_meet_entry_filters_have_layout_and_no_csp_violations`; `tests/test_browser_workflows.py::test_entry_changes_warn_before_cancel_and_return_to_meet_context` |
| F17 | Export meet entries | `tests/test_webapp.py::WebAppTests::test_planned_meet_entries_are_always_editable_and_export_current_state`; `tests/test_browser_workflows.py::test_group_times_multi_age_entry_editing_and_export` |
| F18 | Upload a meet-results source | `tests/test_webapp.py::WebAppTests::test_import_submit_route`; `tests/test_webapp.py::WebAppTests::test_upload_limit_returns_a_friendly_error`; `tests/test_meet_manager.py::test_web_upload_previews_and_imports_real_meet_manager_backup`; `tests/test_hy3_service.py::test_upload_default_accepts_100_files_and_rejects_101`; `tests/test_hy3_service.py::test_upload_rejects_unsafe_or_unhelpful_zip_archives`; `tests/test_upload_throttle.py`; `tests/test_browser_workflows.py::test_multi_meet_import_review_navigation_and_leave_confirmation` |
| F19 | Preview and confirm a result import | `tests/test_import_matching.py`; `tests/test_webapp.py::WebAppTests::test_multi_file_review_keeps_each_meet_target_independent`; `tests/test_webapp.py::WebAppTests::test_multiteam_hy3_requires_unaffiliated_decisions_and_ignores_other_teams`; `tests/test_browser_workflows.py::test_multi_meet_import_review_navigation_and_leave_confirmation`; `tests/test_real_hy3_pipeline.py::RealHy3PipelineTests::test_results_page_lists_imported_swimmers` |
| F20 | Review a retained upload | `tests/test_import_lifecycle_edges.py::test_reopen_uses_retained_artifact_and_remembers_decisions_without_source`; `tests/test_webapp.py::WebAppTests::test_hy3_test_routes`; `tests/test_webapp.py::WebAppTests::test_multiteam_hy3_requires_unaffiliated_decisions_and_ignores_other_teams`; `tests/test_browser_workflows.py::test_multi_meet_import_review_navigation_and_leave_confirmation`; `tests/test_hy3_service.py::test_uploads_are_private_and_same_names_do_not_collide` |
| F21 | Select an exact roster in Individual Times | `tests/test_browser_workflows.py::test_individual_times_roster_selector_changes_exact_membership`; `tests/test_browser_workflows.py::test_individual_times_zero_result_swimmer_and_roster_navigation_are_isolated` |
| F22 | Open and filter one swimmer's result history | `tests/test_webapp.py::WebAppTests::test_swimmer_profile_lists_only_course_seasons_with_results_or_membership`; `tests/test_webapp.py::WebAppTests::test_manual_previous_best_carries_forward_and_official_swim_replaces_it`; `tests/test_webapp.py::WebAppTests::test_detail_meet_filter_has_empty_state_and_excludes_dq_only_options`; `tests/test_browser_workflows.py::test_individual_times_all_seasons_applies_on_first_change`; `tests/test_browser_workflows.py::test_individual_times_filters_entry_gender_and_upload_navigation`; `tests/test_browser_workflows.py::test_meet_results_context_lists_only_participants_and_hides_general_controls`; `tests/test_api_contracts.py::ApiContractTests::test_swimmer_detail_contract` |
| F23 | Explore swimmer progress analysis | `tests/test_api_contracts.py::ApiContractTests::test_swimmer_analysis_contract`; `tests/test_championship_age_integration.py::ChampionshipAgeIntegrationTests::test_results_spreadsheet_relay_and_analysis_share_championship_membership` |
| F24 | Build a Group Times grid | `tests/test_webapp.py::WebAppTests::test_course_season_options_do_not_publish_future_long_course`; `tests/test_webapp.py::WebAppTests::test_spreadsheet_meets_follow_group_participation_not_event_age_labels`; `tests/test_webapp.py::WebAppTests::test_aged_up_swimmer_brings_past_meet_into_current_group_only`; `tests/test_webapp.py::WebAppTests::test_previous_best_uses_actual_course_across_calendar_course_seasons`; `tests/test_webapp.py::WebAppTests::test_manual_previous_best_carries_forward_and_official_swim_replaces_it`; `tests/test_browser_workflows.py::test_coach_edits_previous_best_and_sees_it_only_in_personal_bests`; `tests/test_spreadsheet_service.py::SpreadsheetServiceTests::test_one_group_participant_makes_a_meet_visible_to_every_group_swimmer`; `tests/test_browser_workflows.py::test_group_times_large_grid_virtualizes_and_keeps_keyboard_rows_reachable` |
| F25 | Inspect all results behind a Group Times cell | `tests/test_browser_workflows.py::test_group_times_inspector_layout_colors_and_mobile_dismissal`; `tests/test_real_hy3_pipeline.py::RealHy3PipelineTests::test_inspector_resolves_a_real_standard_for_known_swim` |
| F26 | Export a Group Times result view | `tests/test_webapp.py::WebAppTests::test_spreadsheet_and_workbook_keep_a_meet_when_a_selected_group_swimmer_participated`; `tests/test_webapp.py::WebAppTests::test_group_times_export_preserves_formatted_workbook`; `tests/test_webapp.py::WebAppTests::test_group_times_export_uses_roster_and_entries_without_current_results`; `tests/test_championship_age_integration.py::ChampionshipAgeIntegrationTests::test_export_tabs_and_parent_preview_use_the_same_selected_age` |
| F27 | View time-standard and qualification context | `tests/test_real_hy3_pipeline.py::RealHy3PipelineTests::test_swimmer_detail_results_carry_standard_label`; `tests/test_championship_age_integration.py::ChampionshipAgeIntegrationTests::test_multi_group_standards_are_stable_and_labeled` |
| F28 | Generate and adjust relay lineups | `tests/test_real_hy3_pipeline.py::RealHy3PipelineTests::test_relay_optimal_lineup_has_four_legs`; `tests/test_browser_workflows.py::test_relay_editor_applies_a_custom_lineup`; `tests/test_relays_service.py::RelayServiceTests::test_manual_previous_best_is_a_relay_time_and_dq_is_not` |
| F29 | Create a read-only family link | `tests/test_webapp.py::WebAppTests::test_share_link_url_is_retrievable_after_creation`; `tests/test_webapp.py::WebAppTests::test_share_link_parent_access_spreadsheet_group_only` |
| F30 | Open a family link | `tests/test_webapp.py::WebAppTests::test_share_link_parent_access_is_read_only`; `tests/test_webapp.py::WebAppTests::test_share_link_parent_access_spreadsheet_app_only`; `tests/test_routes_auth_matrix.py` |
| F31 | Revoke a family link | `tests/test_feature_acceptance.py::FeatureAcceptanceTests::test_revoking_a_family_link_ends_current_and_future_access` |
| F32 | Follow the Quick Tour | `tests/test_webapp.py::WebAppTests::test_quick_tour_replaces_groups_and_long_help_page` |
| F33 | Approve and manage club coaches | `tests/test_webapp.py::WebAppTests::test_club_manage_requires_admin_and_scopes_writes_to_current_club`; `tests/test_webapp.py::WebAppTests::test_limited_coach_scope_restricts_view_share_and_upload` |
| F34 | Manage clubs and accounts globally | `tests/test_webapp.py::WebAppTests::test_owner_can_create_edit_clubs_and_review_diagnostics_and_crashes`; `tests/test_webapp.py::WebAppTests::test_owner_can_delete_non_primary_club_and_retain_meet_data`; `tests/test_shared_athletes.py::test_unlinked_source_review_is_on_admin_console` |
| F35 | Review diagnostics and runtime health | `tests/test_browser_workflows.py::test_diagnostics_automatically_samples_response_time_without_refresh`; `tests/test_health.py::test_probe_database_reads_the_sqlite_schema_without_writing` |
| F36 | Record security-relevant activity | `tests/test_webapp.py::WebAppTests::test_audit_log_uses_trusted_forwarded_client_ip`; `tests/test_webapp.py::WebAppTests::test_owner_can_create_edit_clubs_and_review_diagnostics_and_crashes` |
| F37 | Receive recoverable error responses | `tests/test_feature_acceptance.py::FeatureAcceptanceTests::test_missing_pages_return_recoverable_user_and_api_errors`; `tests/test_webapp.py::WebAppTests::test_upload_limit_returns_a_friendly_error` |
| F38 | Enforce protected forms, sessions, and uploads | `tests/test_webapp.py::WebAppTests::test_login_rejects_missing_csrf_token`; `tests/test_hy3_service.py::test_upload_rejects_unsafe_or_unhelpful_zip_archives`; `tests/test_server_config.py::test_waitress_rejects_bodies_at_the_flask_upload_limit` |
| F39 | Use keyboard and mobile-friendly controls | `tests/test_browser_workflows.py::test_filters_accessibility_and_mobile_results_reset_across_cached_views`; `tests/test_browser_workflows.py::test_mobile_navigation_keeps_focus_and_club_context` |

## Running acceptance coverage

The full suite is authoritative because the contracts cross authentication, routing, SQLite, templates, JavaScript, and exports:

```bash
uv run pytest tests/ -q
```

For a quicker browser-free pass:

```bash
uv run pytest tests/ -q -k "not real_hy3 and not browser_workflows"
```

Per-test runtimes are recorded in `docs/test_timings.csv`; the summarized view is `docs/test_timing_summary.md`.

## Cleanup phases 1–3 regression coverage

| Boundary | Populated regression |
| --- | --- |
| Atomic import and retry | `test_cleanup_workflows.py::test_failed_file_rolls_back_identity_meet_results_and_evidence` |
| Review without source | `test_cleanup_workflows.py::test_completed_review_and_summary_survive_source_removal` |
| Request aliases with active writer | `test_cleanup_workflows.py::test_plain_request_aliases_do_not_acquire_writer_or_create_main_schema` |
| Cross-format source deletion and history | `test_cleanup_workflows.py::test_deletion_preserves_other_source_then_removes_all_derived_times`; `test_cleanup_workflows.py::test_deleting_one_plan_preserves_a_source_linked_to_another_plan`; `test_cleanup_workflows.py::test_linked_delete_http_csrf_and_other_club_rows_are_preserved` |
| Query envelope/validation/history | `test_cleanup_workflows.py::test_query_envelope_validation_and_history_share_populated_rows` |
| Registry-driven authentication/family access | `test_cleanup_workflows.py::test_every_registered_query_requires_authentication`; `test_routes_auth_matrix.py::AuthMatrixTests::test_registered_query_family_matrix` |
| Chart, goal and roster context | `test_browser_workflows.py::test_analysis_uses_populated_swimmer_query_and_renders_chart_and_goal` |

Existing populated HY3/MDB, Group Times/export, age eligibility, coach scope, tenant isolation and navigation suites remain required. Empty views alone do not establish acceptance.


## Phase 4–6 acceptance additions

Pane review and idle-runtime acceptance: browser coverage disables navigation past processed panes and scrolls to the next meet. `test_sequential_review_preserves_choices_and_recovers_stale_revision` adds two meets consecutively, preserves Create new swimmer decisions and verifies visible stale-review recovery on a phone viewport. `test_heartbeat_closes_its_connection` checks explicit connection closure and committed heartbeat data using real SQLite. The browser navigates separate meet panes, adds only one and cancels the other; API tests preserve batch atomicity and saved results. Runtime tests verify the heartbeat does not rewrite every second and both upload and confirmation wake an idle processor promptly, without waiting for its 60-second safety poll.

Review CPU and request ownership: `test_review_reads_saved_projection_and_approval_survives_processing` proves review reads do not decode parser artifacts, identity changes reject stale confirmation, and approval is exposed through the API. The multi-file browser test issues three immediate review clicks and verifies one request. Profiling a real 874-athlete file compared old/new candidates, scores and order exactly: 5.772s → 0.249s (23.2×) for matching; no classification or matching thresholds changed.

Integrated backend lifecycle: `tests/test_import_runtime.py` starts the actual web-server command, uploads through HTTP, waits for review without a separate worker, stops the server, queues confirmation, restarts only the server, and verifies application completes. Browser fixtures use the same `src/swimresults/imports/runtime.py` lifecycle.

| Contract | Proof |
| --- | --- |
| F40 durable parse-once, duplicate delivery, source removal, leases, rollback/retry, cancellation | `tests/test_import_worker.py` |
| F41 no copied facts, explicit history policy, owner/CSRF boundary | `tests/test_shared_athletes.py` |
| F42 unified credential login and secure multi-club selection | `tests/test_entry_pages.py` |
| Trusted identity backfill, conflicts, failed cutover/retry | `tests/test_shared_athletes.py`, `tests/test_cleanup_workflows.py` |
| Populated legacy roster repair and current scoped storage | `tests/test_infra_database.py`, `tests/test_seasonal_roster.py` |
| Real HY3/MDB results, standards, relays, Group Times and exports | `tests/test_real_hy3_pipeline.py`, `tests/test_meet_manager.py`, `tests/test_webapp.py` |
| Actual browser upload/review, navigation and charts | `tests/test_browser_workflows.py` |

`tests/_submission_helpers.py` explicitly performs API requests and worker steps using the ordinary Flask client. `tests/test_submission_api.py` covers stopped/running workers, lease recovery, cancelled duplicates, revision conflicts, idempotency, failed reprocessing, migration and JSON errors. No client secretly drains the worker and no database is mocked.

Cancelled/re-uploaded parsed files: `tests/test_submission_api.py::test_cancelled_parsed_upload_reuses_artifact_and_persists_visible_times` removes the original source, restarts the same job with its saved artifact, then verifies exact times through a fresh SQLite connection, identity evidence, swimmer results/history, and duplicate delivery. The multi-meet browser workflow additionally verifies the confirmed time and absence of the cancelled time, opens the unframed saved snapshot, reopens its retained submission with **Update decisions**, and captures CSP violations and page errors. `tests/test_import_lifecycle_edges.py::test_reopen_uses_retained_artifact_and_remembers_decisions_without_source` removes the source and proves reopening retains the artifact and prior choices, performs no new parse, and returns to review.

Disqualification filtering is covered from HY3 record scope through durable participation in `tests/test_hy3_importer.py::Hy3ImporterTests::test_h1_marks_only_the_active_individual_result_disqualified` and `test_disqualified_result_is_stored_with_participation`; result ranking and relay selection additionally prove that DQ datapoints are excluded. Secure app-only restart is covered by `tests/test_webapp.py::WebAppTests::test_admin_restart_requires_owner_reauthentication_and_fixed_callback`.

Deleted-meet re-upload regression: `test_25_deleted_meets_can_be_uploaded_reviewed_and_restored` covers a real 25-file batch through creation, deletion, re-upload, review and restoration, including exact times and intact-upload deduplication. `test_25_file_review_returns_after_meet_deletion` exercises the same re-upload boundary and all 25 review panes in Chromium with CSP/page-error capture.

Deleted import state edges: `tests/test_import_lifecycle_edges.py::test_deleted_saved_review_does_not_claim_results_are_still_saved` proves the retained page describes removed results as history, while `test_confirmation_rejects_a_meet_deleted_while_review_was_open` proves a stale target is rejected atomically and the job remains in review.

## Release cleanup regressions

| Features | Existing acceptance tests added for cleanup |
| --- | --- |
| F12 current roster removal | `tests/test_release_cleanup.py::test_restricted_removal_rejects_every_out_of_scope_member`, `test_mixed_roster_removal_is_atomic`, `test_removal_rolls_back_and_revalidates_after_another_writer`, `test_championship_dob_scope_overrides_imported_age_for_removal`, `test_current_removal_is_club_local_and_missing_roster_fails_closed`, `test_invalid_bulk_ids_and_csrf_cannot_partially_remove_members` |
| F21 exact membership and ages | `tests/test_release_cleanup.py::test_explicit_missing_roster_is_empty_and_historical_detail_keeps_results`, `test_historical_age_projection_preserves_counts_without_full_roster_reads` |
| F21/F22 local search, cached navigation, mobile insights | `tests/test_browser_workflows.py::test_individual_local_search_preserves_selection_and_row_insights`, `test_individual_replacement_requests_and_closed_detail_ignore_late_responses`, `test_first_dynamic_selected_swimmer_loads_once_and_history_reuses_scope`, `test_closing_detail_during_first_dynamic_initialization_stays_closed`, `test_initial_standards_response_cannot_reset_early_scope_choices` |
| F22/F23 independent API projections | `tests/test_release_cleanup.py::test_api_search_and_history_keep_independent_contracts`; strict `tests/test_api_contracts.py::ApiContractTests::test_swimmer_analysis_contract` and championship-age integration |

Coach audit regressions: `tests/test_ui_audit.py` covers lean public assets, recovery and private cache/compression policy; `tests/test_seasonal_roster.py::test_roster_review_rolls_back_and_rejects_changed_membership` covers replacement review; relay service tests cover exact current membership, all-season best times and bounded query output. `test_audit_mobile_group_times_share_scope_and_reference_cache` and `test_meet_entries_use_full_course_catalog_without_program_editor` in the browser suite cover mobile geometry, scope guards, native focus/Escape, dynamic reference reuse and course-catalog entry editing.

First-class manual-result regression: `tests/test_webapp.py::WebAppTests::test_manual_previous_best_carries_forward_and_official_swim_replaces_it` proves coach/CSRF/idempotency and cross-club boundaries, exact null linkage, slower correction precedence, prior-year carry-forward, ordinary-versus-PB visibility, export use, and slower/DQ/equal official supersession. `tests/test_relays_service.py::RelayServiceTests::test_manual_previous_best_is_a_relay_time_and_dq_is_not` proves relay use and deactivation. `tests/test_infra_database.py::InfraDatabaseTests::test_manual_pb_migration_backfills_unlinked_results_and_drops_parallel_table` proves exact 1.10-to-1.11 backfill, audit preservation, table removal, foreign keys, single ownership, and grant rejection. `tests/test_browser_workflows.py::test_coach_edits_previous_best_and_sees_it_only_in_personal_bests` proves inline Save/Cancel presentation under the real CSP.
