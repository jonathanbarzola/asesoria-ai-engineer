# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Investment and support analysts researching publicly available US and Peruvian instruments, and the technical reviewers evaluating the private pilot.

## Product Purpose

AsesorIA lets someone ask an investment research question in Spanish and inspect the evidence for the answer. Success means a useful answer with a verifiable source, or an honest account of what is missing.

## Positioning

The model selects tools; the application controls retrieval provenance, suitability and order authority. Users can give feedback on a specific answer without sharing conversation text with the metrics store.

## Capabilities and Constraints

The browser shows the greeting before authentication. Asking the model and rating a turn require pilot access. The chat cannot execute trades. A separate operator flow for Paper requires the exact approved terms; Azure trading is disabled. An entitlement-free preview, customer claims and a public deployment are not part of this pilot.

## Brand Commitments

AsesorIA is an independent technical challenge project. Use the observed black, fuchsia and off-white palette of [Credicorp's public website](https://grupocredicorp.com/) as a reference, not its logo or an assertion of affiliation. Use concise, plain Spanish in the product.

## Evidence on Hand

The public corpus is recorded in `data/sources.json`. `evidence/azure/apple-json-mode.json` is an observed cited response and `docs/evaluation.md` distinguishes the independent hosted cases from scripted fixtures. There is no verified Paper submission.

## Product Principles

- Put the question and the evidence ahead of model telemetry.
- Show a missing token count as unavailable, not zero.
- Never imply that advice, a thumbs vote or chat prose can place an order.
