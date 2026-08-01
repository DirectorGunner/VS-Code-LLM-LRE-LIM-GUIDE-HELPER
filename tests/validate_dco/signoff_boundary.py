"""Static test mixins for validate_dco."""

from __future__ import annotations

from tests._validate_dco_target_support import (
    BASE_SHA,
    DCO,
    FakeOpener,
    FakeResponse,
    Path,
    REPOSITORY,
    REPOSITORY_ID,
    SIGNED,
    WORK_DIR,
    api_fixture,
    commit,
    compare_url,
    json_bytes_at_size,
    parsed_commit,
    pull_payload,
    pull_url,
    sha,
    tempfile,
)
class WholeLineSignoffPart1:
    def test_valid_whole_lines(self):
        messages = [
            SIGNED,
            "Title\r\n\r\nSigned-off-by: Ada Lovelace <ada@example.com>\r\n",
            "Work\n\nReviewed-by: X <x@y.example>\nSigned-off-by: A <a@b.example>",
            "Fix\n\nSigned-off-by: Åda Lovelace <ada@example.com>",
        ]
        for message in messages:
            with self.subTest(message=message):
                self.assertTrue(DCO.message_has_signoff(message))

    def test_malformed_or_non_whole_lines_fail(self):
        messages = [
            "Fix Signed-off-by: Ada <ada@example.com> inline",
            "Fix\n  Signed-off-by: Ada <ada@example.com>",
            "Fix\nSigned-off-by:",
            "Fix\nSigned-off-by: Ada",
            "Fix\nSigned-off-by: <ada@example.com>",
            "Fix\nSigned-off-by: Ada <a@b@example.com>",
            "Fix\nSigned-off-by: Ada <a@ example.com>",
            "Fix\nSigned-off-by: Ada <a@example.com> trailing",
            "Fix\nSigned-off-by: Ada <a@example.com> ",
            "Fix\nSigned-off-by: Ada > <a@example.com>",
            "Fix\nSigned-off-by: Ada\x00 <a@example.com>",
            "Fix\nSigned-off-by: Ada <a\x00@example.com>",
        ]
        for message in messages:
            with self.subTest(message=message):
                self.assertFalse(DCO.message_has_signoff(message))

    def test_non_string_fails_closed(self):
        for value in (None, [], {}, 7):
            with self.subTest(value=value):
                self.assertFalse(DCO.message_has_signoff(value))

class CommitEvaluationPart1:
    def test_signed_merge_is_checked_and_passes(self):
        merge = parsed_commit(commit(3, parents=[sha(1), sha(2)]))
        result = DCO.evaluate([merge], exempt_dependabot=False)
        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["failed"], [])

    def test_unsigned_merge_fails(self):
        merge = parsed_commit(commit(3, "merge", parents=[sha(1), sha(2)]))
        result = DCO.evaluate([merge], exempt_dependabot=False)
        self.assertEqual([item["sha"] for item in result["failed"]], [sha(3)])

    def test_dependabot_requires_both_pr_and_commit_provenance(self):
        bot = parsed_commit(commit(1, "bump", login="dependabot[bot]", author_type="Bot"))
        self.assertEqual(DCO.evaluate([bot], exempt_dependabot=True)["exempt"], [sha(1)])
        self.assertEqual(len(DCO.evaluate([bot], exempt_dependabot=False)["failed"]), 1)

    def test_other_or_spoofed_bot_is_not_exempt(self):
        entries = [
            parsed_commit(commit(1, "bump", login="renovate[bot]", author_type="Bot")),
            parsed_commit(commit(2, "bump", login="dependabot[bot]", author_type="User")),
        ]
        result = DCO.evaluate(entries, exempt_dependabot=True)
        self.assertEqual(result["exempt"], [])
        self.assertEqual(len(result["failed"]), 2)

class RepositoryBoundApiPart1:
    def test_short_pr_binds_identity_and_headers(self):
        entries = [commit(1), commit(2)]
        event, opener = api_fixture(entries)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["coverage"], "compare-base-head")
        self.assertEqual(result["head_sha"], sha(2))
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["api_pages"], 3)
        self.assertEqual(len(opener.calls), 3)
        for request, timeout in opener.calls:
            headers = dict(request.header_items())
            self.assertEqual(headers["Authorization"], "Bearer token-value")
            self.assertEqual(headers["User-agent"], "agent-kaizen-dco-validator")
            self.assertEqual(headers["X-github-api-version"], DCO.API_VERSION)
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, DCO.REQUEST_TIMEOUT_SECONDS)

    def test_event_repository_name_mismatch_fails_before_api(self):
        entries = [commit(1)]
        event, opener = api_fixture(entries)
        event["repository"]["full_name"] = "attacker/elsewhere"
        with self.assertRaisesRegex(DCO.DcoError, "workflow repository") as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "REPOSITORY_MISMATCH")
        self.assertEqual(opener.calls, [])

    def test_event_repository_id_mismatch_fails_before_api(self):
        entries = [commit(1)]
        event, opener = api_fixture(entries)
        event["pull_request"]["base"]["repo"]["id"] += 1
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "REPOSITORY_MISMATCH")
        self.assertEqual(opener.calls, [])

    def test_repository_dot_segment_is_rejected(self):
        entries = [commit(1)]
        event, opener = api_fixture(entries)
        event["repository"]["full_name"] = "../repo"
        event["pull_request"]["base"]["repo"]["full_name"] = "../repo"
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, "../repo", "token-value", opener)
        self.assertEqual(caught.exception.code, "REPOSITORY_INVALID")
        self.assertEqual(opener.calls, [])

    def test_api_head_mismatch_fails_closed(self):
        entries = [commit(1)]
        payload = pull_payload(1, sha(1))
        event, opener = api_fixture(entries, payload=payload)
        opener.routes[pull_url()][0] = FakeResponse(
            pull_payload(1, sha(9)),
            url=pull_url(),
        )
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "PR_STATE_MISMATCH")

    def test_pr_change_during_fetch_fails_closed(self):
        entries = [commit(1)]
        payload = pull_payload(1, sha(1))
        final = pull_payload(2, sha(1))
        event, opener = api_fixture(entries, payload=payload, final_payload=final)
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "PR_CHANGED_DURING_VALIDATION")

    def test_compare_base_mismatch_fails_closed(self):
        entries = [commit(1)]
        event, opener = api_fixture(entries)
        url = compare_url(sha(1))
        value = {
            "total_commits": 1,
            "ahead_by": 1,
            "base_commit": {"sha": "b" * 40},
            "merge_base_commit": {"sha": BASE_SHA},
            "commits": entries,
        }
        opener.routes[url] = [FakeResponse(value, url=url)]
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "BASE_SHA_MISMATCH")

    def test_api_timeout_fails_closed(self):
        entries = [commit(1)]
        event, _ = api_fixture(entries)

        def timeout_opener(request, timeout):
            raise TimeoutError

        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", timeout_opener)
        self.assertEqual(caught.exception.code, "API_UNAVAILABLE")

    def test_malformed_token_fails_before_api(self):
        entries = [commit(1)]
        event, opener = api_fixture(entries)
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token value", opener)
        self.assertEqual(caught.exception.code, "TOKEN_INVALID")
        self.assertEqual(opener.calls, [])

    def test_malformed_commit_shape_is_infrastructure_error(self):
        entries = [commit(1)]
        event, opener = api_fixture(entries)
        bad_url = compare_url(sha(1))
        bad_value = {
            "total_commits": 1,
            "ahead_by": 1,
            "base_commit": {"sha": BASE_SHA},
            "merge_base_commit": {"sha": BASE_SHA},
            "commits": [{"sha": sha(1)}],
        }
        opener.routes[bad_url] = [FakeResponse(bad_value, url=bad_url)]
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "API_SHAPE_INVALID")

    def test_duplicate_commit_sha_is_infrastructure_error(self):
        entries = [commit(1), commit(1)]
        payload = pull_payload(2, sha(1))
        event, opener = api_fixture(entries, payload=payload)
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "API_COMMIT_DUPLICATE")

class PaginationAndCoveragePart1:
    def test_101_commits_follow_link_and_cover_all(self):
        entries = [commit(index) for index in range(1, 102)]
        event, opener = api_fixture(entries)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["total"], 101)
        self.assertEqual(result["api_pages"], 4)

    def test_exactly_250_commits_are_complete_without_fallback(self):
        entries = [commit(index) for index in range(1, 251)]
        event, opener = api_fixture(entries)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["total"], 250)
        self.assertEqual(result["coverage"], "compare-base-head")
        self.assertEqual(result["api_pages"], 5)

    def test_251_commits_are_fully_paginated_by_compare(self):
        entries = [commit(index) for index in range(1, 252)]
        event, opener = api_fixture(entries)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["total"], 251)
        self.assertEqual(result["coverage"], "compare-base-head")
        self.assertEqual(result["api_pages"], 5)

    def test_compare_checks_unsigned_commit_beyond_pr_endpoint_cap(self):
        entries = [commit(index) for index in range(1, 252)]
        entries[-1] = commit(251, "unsigned final commit")
        event, opener = api_fixture(entries)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "DENIED")
        self.assertEqual([item["sha"] for item in result["failed"]], [sha(251)])

    def test_compare_count_drift_fails_closed(self):
        entries = [commit(index) for index in range(1, 252)]
        event, opener = api_fixture(entries, compare_total=252)
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "COMMIT_COUNT_MISMATCH")

    def test_compare_page_count_drift_fails_closed(self):
        entries = [commit(index) for index in range(1, 102)]
        event, opener = api_fixture(entries)
        second_url = compare_url(sha(101), page=2)
        value = {
            "total_commits": 102,
            "ahead_by": 102,
            "base_commit": {"sha": BASE_SHA},
            "merge_base_commit": {"sha": BASE_SHA},
            "commits": entries[100:],
        }
        opener.routes[second_url] = [FakeResponse(value, url=second_url)]
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "COMMIT_COUNT_MISMATCH")

    def test_short_endpoint_result_fails_closed(self):
        entries = [commit(index) for index in range(1, 201)]
        event, opener = api_fixture(entries, compared=entries[:100])
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "COMMIT_COVERAGE_INCOMPLETE")

    def test_external_next_link_is_rejected_before_token_can_follow(self):
        entries = [commit(1), commit(2)]
        payload = pull_payload(2, sha(2))
        event, opener = api_fixture(entries, payload=payload)
        first_url = compare_url(sha(2))
        value = {
            "total_commits": 2,
            "ahead_by": 2,
            "base_commit": {"sha": BASE_SHA},
            "merge_base_commit": {"sha": BASE_SHA},
            "commits": [entries[0]],
        }
        opener.routes[first_url] = [
            FakeResponse(
                value,
                url=first_url,
                link='<https://attacker.example/steal?page=2>; rel="next"',
            )
        ]
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "API_LINK_INVALID")
        self.assertEqual(len(opener.calls), 2)

    def test_pagination_loop_is_rejected(self):
        entries = [commit(1), commit(2)]
        payload = pull_payload(2, sha(2))
        event, opener = api_fixture(entries, payload=payload)
        first_url = compare_url(sha(2))
        value = {
            "total_commits": 2,
            "ahead_by": 2,
            "base_commit": {"sha": BASE_SHA},
            "merge_base_commit": {"sha": BASE_SHA},
            "commits": [entries[0]],
        }
        opener.routes[first_url] = [
            FakeResponse(value, url=first_url, link=f'<{first_url}>; rel="next"')
        ]
        with self.assertRaises(DCO.DcoError) as caught:
            DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(caught.exception.code, "API_PAGINATION_LOOP")

class BotProvenancePart1:
    def test_native_dependabot_pr_is_exempt(self):
        entries = [commit(1, "bump", login="dependabot[bot]", author_type="Bot")]
        payload = pull_payload(
            1,
            sha(1),
            login="dependabot[bot]",
            user_type="Bot",
        )
        event, opener = api_fixture(entries, payload=payload)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["exempt"], [sha(1)])
        self.assertEqual(result["checked"], 0)

    def test_human_pr_cannot_spoof_dependabot_commit_author(self):
        entries = [commit(1, "bump", login="dependabot[bot]", author_type="Bot")]
        event, opener = api_fixture(entries)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "DENIED")
        self.assertEqual(result["exempt"], [])

    def test_dependabot_named_fork_is_not_exempt(self):
        entries = [commit(1, "bump", login="dependabot[bot]", author_type="Bot")]
        payload = pull_payload(
            1,
            sha(1),
            login="dependabot[bot]",
            user_type="Bot",
            head_repository="attacker/fork",
        )
        event, opener = api_fixture(entries, payload=payload)
        result = DCO.validate(event, REPOSITORY, "token-value", opener)
        self.assertEqual(result["status"], "DENIED")

class InputBoundaryContractPart1:
    def test_event_exact_limit_is_accepted_and_limit_plus_one_is_denied(self):
        with tempfile.TemporaryDirectory(dir=WORK_DIR) as temp_dir:
            event_path = Path(temp_dir) / "event.json"
            event_path.write_bytes(json_bytes_at_size(DCO.MAX_EVENT_BYTES))
            accepted = DCO._read_event(str(event_path))
            self.assertEqual(len(accepted["padding"]), DCO.MAX_EVENT_BYTES - len(b'{"padding":""}'))
            event_path.write_bytes(json_bytes_at_size(DCO.MAX_EVENT_BYTES + 1))
            with self.assertRaises(DCO.DcoError) as denied:
                DCO._read_event(str(event_path))
        self.assertEqual(denied.exception.code, "EVENT_TOO_LARGE")

    def test_api_response_exact_limit_is_accepted_and_limit_plus_one_is_denied(self):
        exact = json_bytes_at_size(DCO.MAX_RESPONSE_BYTES)
        opener = FakeOpener({pull_url(): [FakeResponse(url=pull_url(), raw=exact)]})
        accepted = DCO.GitHubApi("token-value", REPOSITORY, REPOSITORY_ID, opener).pull(17)
        self.assertEqual(len(accepted["padding"]), DCO.MAX_RESPONSE_BYTES - len(b'{"padding":""}'))

        oversized = json_bytes_at_size(DCO.MAX_RESPONSE_BYTES + 1)
        opener = FakeOpener({pull_url(): [FakeResponse(url=pull_url(), raw=oversized)]})
        with self.assertRaises(DCO.DcoError) as denied:
            DCO.GitHubApi("token-value", REPOSITORY, REPOSITORY_ID, opener).pull(17)
        self.assertEqual(denied.exception.code, "API_RESPONSE_TOO_LARGE")
