import unittest

from app.rag.retriever import (
    MIN_SIMILARITY,
    clear_retriever_cache,
    dense_search,
    get_bm25_index,
    get_collection,
    hybrid_search,
    reciprocal_rank_fusion,
    tokenize,
)


class TestTokenize(unittest.TestCase):
    def test_unescapes_docling_markdown_and_splits_identifiers(self):
        tokens = tokenize(r"Check user\_devices and emailTaskExecutor in spring\-boot")
        self.assertIn("user_devices", tokens)
        self.assertIn("user", tokens)
        self.assertIn("devices", tokens)
        self.assertIn("emailtaskexecutor", tokens)
        self.assertIn("email", tokens)
        self.assertIn("task", tokens)
        self.assertIn("executor", tokens)

    def test_strips_straight_and_curly_possessives(self):
        self.assertEqual(tokenize("What is the CEO's phone number?"), ["ceo", "phone", "number"])
        self.assertEqual(tokenize("server’s endpoint's timeout"), ["server", "endpoint", "timeout"])

    def test_preserves_negation_words(self):
        tokens = tokenize("not able to connect, no route, never retry")
        for word in ("not", "no", "never"):
            self.assertIn(word, tokens)


class TestHybridRetriever(unittest.TestCase):
    GOLDEN_CASES = [
        ("UnknownHostException for MySQL Host", "01_spring_boot_mysql_hikari_runbook.md", "developer"),
        ("HikariPool-1 connection timeout", "01_spring_boot_mysql_hikari_runbook.md", "developer"),
        ("why does PDF OCR crash on 512MB container", "02_fastapi_ocr_oom_memory_runbook.md", "developer"),
        ("emailTaskExecutor async thread pool", "04_spring_async_email_and_tenant_lookup_runbook.md", "developer"),
        ("IncorrectResultSizeDataAccessException Query did not return a unique result", "06_postmortem_fcm_device_token_500_error.md", "developer"),
        ("RabbitMQ replyCode 312 NO_ROUTE", "07_postmortem_rabbitmq_outbox_dlq_backlog.md", "sre_admin"),
        ("Outfit-Regular font not found in assets", "10_mobile_release_and_fcm_troubleshooting_guide.md", "developer"),
    ]

    @classmethod
    def setUpClass(cls):
        # Warm cache once for the suite
        clear_retriever_cache()
        cls.collection = get_collection()
        cls.bm25_data = get_bm25_index()

    def test_collection_uses_cosine_space(self):
        config = self.collection.configuration_json
        self.assertEqual(config["hnsw"]["space"], "cosine")
        self.assertGreater(self.collection.count(), 0)

    def test_golden_queries_rank_expected_source_first(self):
        for query, expected_file, role in self.GOLDEN_CASES:
            with self.subTest(query=query, role=role):
                results = hybrid_search(query, role=role, final_top_k=4)
                self.assertTrue(results, f"Expected results for query: {query}")
                top = results[0]
                self.assertEqual(top["metadata"].get("source_file"), expected_file)
                self.assertTrue(top["citation"].startswith(f"[{expected_file}"))
                self.assertGreater(top["rrf_score"], 0.0)
                if "similarity" in top:
                    self.assertGreaterEqual(top["similarity"], MIN_SIMILARITY)
                    self.assertLessEqual(top["similarity"], 1.0001)

    def test_hybrid_matches_or_beats_dense_only_recall(self):
        dense_hits = 0
        hybrid_hits = 0
        for query, expected_file, role in self.GOLDEN_CASES:
            d_files = [r["metadata"].get("source_file") for r in dense_search(query, top_k=4)]
            h_files = [r["metadata"].get("source_file") for r in hybrid_search(query, role=role, final_top_k=4)]
            if expected_file in d_files:
                dense_hits += 1
            if expected_file in h_files:
                hybrid_hits += 1

        total = len(self.GOLDEN_CASES)
        print(f"\n[Recall@4] Dense-only: {dense_hits}/{total} | Hybrid RRF: {hybrid_hits}/{total}")
        self.assertEqual(hybrid_hits, total)
        self.assertGreaterEqual(hybrid_hits, dense_hits)

    def test_role_isolation_blocks_sre_admin_docs_for_developer(self):
        restricted_files = {
            "07_postmortem_rabbitmq_outbox_dlq_backlog.md",
            "08_security_auth_and_internal_key_policy.md",
        }
        for q in ("X-Internal-Key security policy", "RabbitMQ replyCode 312 NO_ROUTE"):
            dev_files = {r["metadata"].get("source_file") for r in hybrid_search(q, role="developer")}
            self.assertTrue(dev_files.isdisjoint(restricted_files), f"Developer leaked restricted docs: {dev_files}")

            spoof_files = {
                r["metadata"].get("source_file")
                for r in hybrid_search(q, role="developer", filters={"role_sre_admin": True})
            }
            self.assertTrue(spoof_files.isdisjoint(restricted_files), f"Filter spoof leaked docs: {spoof_files}")

        sre_files = {
            r["metadata"].get("source_file")
            for r in hybrid_search("X-Internal-Key security policy", role="sre_admin")
        }
        self.assertIn("08_security_auth_and_internal_key_policy.md", sre_files)

        with self.assertRaises(ValueError):
            hybrid_search("test", role="invalid_role")

    def test_metadata_filters_single_and_multi_key(self):
        postmortem_res = hybrid_search("connection error", filters={"doc_type": "postmortem"})
        self.assertTrue(postmortem_res)
        for r in postmortem_res:
            self.assertEqual(r["metadata"].get("doc_type"), "postmortem")

        ai_res = hybrid_search("PDF OCR memory spike", filters={"service": "fastapi-ai"})
        self.assertTrue(ai_res)
        for r in ai_res:
            self.assertEqual(r["metadata"].get("service"), "fastapi-ai")

        multi_res = hybrid_search(
            "MySQL connection timeout",
            filters={"service": "spring-boot", "doc_type": "runbook"},
        )
        self.assertTrue(multi_res)
        for r in multi_res:
            self.assertEqual(r["metadata"].get("service"), "spring-boot")
            self.assertEqual(r["metadata"].get("doc_type"), "runbook")

    def test_edge_cases_and_out_of_scope_similarity_cutoff(self):
        self.assertEqual(hybrid_search(""), [])
        self.assertEqual(hybrid_search("   "), [])
        self.assertEqual(hybrid_search("MySQL timeout", filters={"service": "does-not-exist"}), [])

        oos_results = hybrid_search("how to deploy Kubernetes helm charts on AWS EKS")
        for r in oos_results:
            self.assertIsNone(
                r.get("similarity"),
                "Out-of-scope query should fail dense MIN_SIMILARITY threshold",
            )

    def test_rrf_merges_duplicate_chunk_scores(self):
        sparse = [{"id": "c1", "document": "doc1", "metadata": {"source_file": "a.md"}, "bm25_score": 12.5}]
        dense = [{"id": "c1", "document": "doc1", "metadata": {"source_file": "a.md"}, "similarity": 0.81}]
        fused = reciprocal_rank_fusion(sparse_results=sparse, dense_results=dense, final_top_k=4)
        self.assertEqual(len(fused), 1)
        self.assertEqual(fused[0]["citation"], "[a.md]")
        self.assertAlmostEqual(fused[0]["similarity"], 0.81)
        self.assertAlmostEqual(fused[0]["bm25_score"], 12.5)
        self.assertAlmostEqual(fused[0]["rrf_score"], 2.0 / 61.0)

    def test_cache_invalidation_and_rebuild(self):
        _ = hybrid_search("HikariPool-1")
        self.assertEqual(get_bm25_index.cache_info().currsize, 1)
        self.assertEqual(get_collection.cache_info().currsize, 1)

        clear_retriever_cache()
        self.assertEqual(get_bm25_index.cache_info().currsize, 0)
        self.assertEqual(get_collection.cache_info().currsize, 0)

        rebuilt = hybrid_search("HikariPool-1")
        self.assertTrue(rebuilt)
        self.assertEqual(get_bm25_index.cache_info().currsize, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
