---
name: api-to-testcase-generator
description: 从脱敏契约提取入口、正反请求、错误和禁止副作用。HTTP 还须核对 OpenAPI、状态码和响应头。
---

# api-to-testcase-generator

Offline selection adapted from https://github.com/lambdatest/agent-skills/tree/9ff5c6afb1a9b996139f691ec34911eda62af2b3/api-skill/api-to-testcase-generator/SKILL.md by TestMu AI / LambdaTest. MIT (see bundled LICENSE). Examples and links abridged for protocol-neutral, offline use.

## Step 1 — Parse the API Definition

Extract from the input:
- **Endpoints**: method + path (e.g., `POST /probe`)
- **Request**: headers, query params, path params, body schema (required vs optional fields, types)
- **Response**: status codes, response body schema, headers
- **Auth**: Bearer token, API key, Basic auth, OAuth2
- **Constraints**: min/max, enum values, format (email, uuid, date-time), nullable

If input is ambiguous or incomplete, ask the user to clarify before generating.

## Step 2 — Determine Test Strategy

For each endpoint, generate tests across these categories:

#### ✅ Happy Path Tests
- Valid request with all required fields → expect `2xx`
- Valid request with all optional fields included
- Minimal valid request (required fields only)

#### ❌ Validation / Error Tests
- Missing required fields → expect `400`/`422`
- Invalid field types (string where int expected, etc.)
- Out-of-range values (below min, above max)
- Invalid enum values
- Malformed request body (invalid JSON)
- Extra/unknown fields (if strict validation expected)

#### 🔒 Auth / Authorization Tests
- No auth token → expect `401`
- Invalid/expired token → expect `401`
- Insufficient permissions → expect `403`
- Valid token → expect success

#### 🔍 Edge Cases
- Empty string / null for optional fields
- Maximum-length strings
- Boundary values (min, max, min-1, max+1)
- Special characters in string fields
- Idempotency (repeat same request — does it behave correctly?)


- For native operations use actual protocol outcomes.

## Step 3 — Generate Test Code

**General principles:**
- Each test should be atomic and independent (no shared mutable state)
- Use descriptive test names: `test_probe_accepts_valid_input`
- Parameterize similar tests where appropriate (pytest `@pytest.mark.parametrize`, Jest `test.each`)
- Group tests by endpoint in a class or describe block
- Extract base URL, auth tokens, and reusable fixtures into a shared setup section
- Assert on: status code, response body fields, response headers (content-type), response time if relevant

## Step 4 — Output Structure

Present output as:
1. **Summary table** — endpoints covered, test count per category
2. **Test file(s)** — complete, runnable code
3. **Setup instructions** — how to install deps and run the suite
4. **Coverage gaps** — any untestable scenarios due to missing spec info

## Quality Checklist

Before delivering output, verify:
- [ ] Every documented status code has at least one test
- [ ] All required fields have a "missing field" test
- [ ] Auth-protected endpoints have an unauthenticated test
- [ ] Parametrized tests used where inputs vary but assertion logic is identical
- [ ] Test names are descriptive and follow `verb_condition_expectation` pattern
- [ ] Fixtures/setup code is DRY and reusable
- [ ] Instructions to run the suite are included
