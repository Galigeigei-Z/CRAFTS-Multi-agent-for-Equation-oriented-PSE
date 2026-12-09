# CRAFTS

CRAFTS is a seven-agent, chemical-engineering-knowledge-informed LangGraph
workflow for constructing inspectable equation-oriented process models from
natural-language requirements and optional process-flow-diagram evidence.

The collaborating roles cover input understanding, intent routing, visual
description, topology generation, specification generation, debugging, and
optimization. Three schema-critical roles are fine-tuned for VisualGraphIR,
TopologyIR, and SpecIR generation. Deterministic gates validate the promoted
artifacts before model construction, solving, and eligible optimization;
unsupported or invalid trajectories fail closed.

## Paper

**[CRAFTS: Collaborative Role-Adaptive Fine-Tuning of LLM Agents for Chemical
Process Simulation](https://arxiv.org/abs/2608.01369)**

## Preliminary code draft

> **Status: preliminary draft.** This repository contains an early, partial
> release of the CRAFTS framework code for reference. It does not yet run the
> complete workflow end to end, and interfaces may change before the full
> release.

The [`crafts/`](crafts/) directory contains the case-independent framework
components:

| Directory | Contents |
|---|---|
| [`core/contracts/nc_v5/`](crafts/core/contracts/nc_v5/) | JSON schemas for VisualGraphIR, TopologyIR, SpecIR, BuildPlanIR, and the stage, binding, and terminal records |
| [`orchestrator/nc_v5/`](crafts/orchestrator/nc_v5/) | LangGraph state graph, workflow state, run identity, attempt store, retry and stop control, and terminal outcomes |
| [`orchestrator/`](crafts/orchestrator/) | Role policy, Debug contract, structured-output harness, LangChain model boundary, visual graph canonicalization, and runtime environment record |
| [`compiler/`](crafts/compiler/) | TopologyIR validation, capability-based port binding, and compilation of accepted topology and specifications into a BuildPlanIR |
| [`stage3_specs_solve/`](crafts/stage3_specs_solve/) | SpecIR construction, degree-of-freedom consistency check, executable chemical engineering contract, candidate binding, and optimization-plan contract |
| [`che_knowledge/`](crafts/che_knowledge/) | Compositional chemical engineering skill catalog and role-scoped retrieval |
| [`topology_contract_validator.py`](crafts/topology_contract_validator.py) | Topology contract validator |

Not included in this draft: the full agent runtime and role prompts, the
Visual Descriptor and model-serving code, the case registry and case-specific
solve runners, fine-tuned adapter weights, benchmark cases, and experiment
results.

### Requirements

Python 3.10 or later with the packages in
[`crafts/requirements.txt`](crafts/requirements.txt). Executing compiled
models additionally requires [IDAES](https://github.com/IDAES/idaes-pse) and
[Pyomo](https://github.com/Pyomo/pyomo).

## OpenIDAES-450

OpenIDAES-450 is the 450-case benchmark used in the CRAFTS study. It covers
water treatment, critical-mineral processing, chemical reaction and separation,
and power systems. Cases connect process descriptions and specifications to
reference models and available numerical results.

**OpenIDAES-450 will be released in a future update of this repository.**

## Citation

If you refer to CRAFTS or OpenIDAES-450, cite our paper, [CRAFTS: Collaborative Role-Adaptive Fine-Tuning of LLM Agents for Chemical Process Simulation](https://arxiv.org/abs/2608.01369), and acknowledge the IDAES project.

## Acknowledgments

We thank the IDAES developers and contributors for the process-modeling framework,
unit-model and property-package libraries, examples, and open-source infrastructure
that support the IDAES-based cases and the CRAFTS execution workflow.

- [IDAES project website](https://idaes.org/)
- [IDAES source code on GitHub](https://github.com/IDAES/idaes-pse)
- [IDAES documentation](https://idaes-pse.readthedocs.io/en/stable/)
- [IDAES framework publication — Lee et al. (2021)](https://doi.org/10.1002/amp2.10095)

We also acknowledge [Pyomo](https://github.com/Pyomo/pyomo),
[WaterTAP](https://github.com/watertap-org/watertap), and the other upstream
projects that provide the benchmark's reference examples.

## Contact

Questions, feedback, or collaboration ideas are welcome. Feel free to contact me: "Ziyun_Zhang@u.nus.edu/Ziyoon_Zhang@outlook.com"
