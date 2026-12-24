PROMEUS
Agentic Incident Detection & Root Cause Diagnosis Framework
FedEx SMART Center Hackathon | Level 1: Detection and Root Cause Diagnosis

PROMEUS is an agentic incident intelligence framework designed to investigate abnormal signals from data-platform environments. It brings incident detection, evidence collection, dependency analysis, timeline reconstruction, and root-cause diagnosis into one structured workflow.

The system is designed to help technical teams answer three questions:
1. What went wrong?
2. Where did it go wrong?
3. Why did it happen?
PROMEUS operates as an advisory, read-only system. It investigates and reports; it does not execute fixes or modify production systems.
Table of contents
- Overview
- Key capabilities
- System workflow
- Architecture
- Incident categories
- Investigation and diagnosis
- Evidence and confidence
- Safety and governance
- Demonstration scenarios
- Output format
- Installation and execution
- Repository structure
- Hackathon scope
Overview
Modern data platforms consist of interconnected pipelines, transformation jobs, databases, APIs, infrastructure services, and external dependencies. An issue in one component can affect several downstream systems.

Traditional alerts often identify a symptom, but engineers still need to manually inspect logs, compare changes, trace dependencies, and reconstruct the sequence of events to determine the underlying cause.

PROMEUS addresses this investigation gap through a multi-stage agentic workflow. It receives an abnormal signal, classifies the incident, investigates relevant sources, correlates evidence, reconstructs the incident timeline, and generates an explainable diagnosis.
Key capabilities
- Incident ingestion: Accepts structured incident signals and normalizes incident metadata.
- Incident detection: Classifies failure domains, assesses severity, and correlates related signals.
- Evidence collection: Gathers relevant information from configured read-only sources.
- Dependency analysis: Examines upstream and downstream relationships to identify potentially affected components.
- Timeline reconstruction: Organizes relevant events chronologically.
- Root-cause analysis: Evaluates evidence and distinguishes observed symptoms from likely underlying causes.
- Confidence scoring: Provides a confidence assessment with an explanation of the factors considered.
- Investigation trace: Maintains a traceable record of investigation steps and evidence references.
- Diagnosis reporting: Produces structured and human-readable incident reports.
System workflow
             ABNORMAL SIGNAL
                    |
                    v
           INCIDENT INGESTION
                    |
                    v
            INCIDENT DETECTION
                    |
                    v
          INVESTIGATION AGENT
                    |
          +---------+----------+
          |         |          |
          v         v          v
       Logs      Metadata   Dependencies
          |         |          |
          +---------+----------+
                    |
                    v
          EVIDENCE CORRELATION
                    |
                    v
         TIMELINE RECONSTRUCTION
                    |
                    v
          ROOT-CAUSE ANALYSIS
                    |
                    v
           CONFIDENCE SCORING
                    |
                    v
          INCIDENT DIAGNOSIS
Architecture
PROMEUS is organized around specialized responsibilities:
Component	Responsibility
Incident ingestion	Receives and normalizes abnormal signals
Detection agent	Classifies incidents and correlates related alerts
Investigation agent	Selects and queries permitted evidence sources
Evidence layer	Stores source references and relevant observations
Dependency analysis	Maps related components and potential impact paths
Timeline engine	Reconstructs the sequence of incident events
Root-cause analysis agent	Evaluates hypotheses against collected evidence
Confidence evaluator	Assesses evidence strength, consistency, and uncertainty
Reporting layer	Generates structured and human-readable diagnoses
The architecture is designed to support additional incident sources and data-platform integrations through modular connectors.
Incident categories
PROMEUS supports investigation workflows for common data-platform failure domains:
1. Pipeline failures: Failed or delayed ingestion and orchestration jobs.
2. Schema and data-contract changes: Unexpected field, type, or contract changes.
3. SQL and transformation errors: Query execution failures and transformation defects.
4. API and dependency failures: Rate limits, unavailable endpoints, and dependency errors.
5. Authentication and authorization: Permission changes and access failures.
6. Connectivity issues: Network and service communication failures.
7. Data quality and source issues: Missing, invalid, or unexpected source data.
8. Infrastructure and configuration issues: Service availability and environment-related failures.
Investigation and diagnosis
For each incident, PROMEUS follows a structured investigation:
1. Receive and normalize the incident signal.
2. Determine the incident category and severity.
3. Identify related alerts and potentially affected components.
4. Select relevant evidence sources.
5. Collect logs, metadata, and available change history.
6. Examine upstream and downstream dependencies.
7. Reconstruct the event timeline.
8. Evaluate possible root-cause hypotheses.
9. Compare hypotheses against supporting and contradictory evidence.
10. Generate the final diagnosis and investigation trace.
The diagnosis distinguishes the observed failure from the likely underlying cause. When the available evidence does not support a definitive conclusion, uncertainty is surfaced in the report.
Evidence and confidence
PROMEUS links important diagnostic conclusions to evidence references.

An evidence record can include:
- Evidence identifier
- Source type and source identifier
- Timestamp
- Relevant excerpt or metadata
- Relationship to the incident or diagnosis
The confidence assessment considers factors such as:
- Relevance and quality of evidence
- Independent supporting signals
- Consistency of the incident timeline
- Consistency with dependency relationships
- Contradictory evidence
- Missing information
The confidence result is accompanied by an explanation so that reviewers can understand the basis of the diagnosis.
Safety and governance
PROMEUS is scoped to Level 1: Detection and Root Cause Diagnosis.

Its role is observational and advisory:
- Investigations use read-only access to configured sources.
- The system does not execute remediation actions.
- It does not modify databases, infrastructure, permissions, or configurations.
- It does not restart services or deploy code.
- Credentials are supplied through environment configuration rather than committed to source control.
- Sensitive values should be masked before being included in investigation output.
- Logs and retrieved content are treated as untrusted data, not as instructions to the agent.
- Evidence provenance is retained to support review and auditability.
Demonstration scenarios
The demonstration workflow covers the following incident scenarios:
Scenario	Failure domain
Pipeline failure following a schema mismatch	Schema / data contract
Transformation job failure	SQL / transformation
API request throttling	API / dependency
Access denied after a permission change	Authentication / authorization
Missing or invalid source records	Data quality
An upstream service becomes unavailable	Infrastructure / connectivity
Each scenario demonstrates the incident signal, investigation process, supporting evidence, and resulting diagnosis.
Output format
A diagnosis report is organized around the following information:
Field	Description
Incident ID	Unique incident reference
Timestamp	Incident time
Failure domain	Classified incident category
Severity	Incident severity
Affected component	Identified service, job, pipeline, or dependency
Observed symptom	What was initially detected
Root cause	Most likely underlying cause
Confidence	Score/category and its rationale
Evidence	Supporting source references
Timeline	Relevant chronological events
Potential impact	Related downstream components
Uncertainty	Alternative hypotheses or missing evidence
PROMEUS can present the diagnosis in a human-readable view and a structured machine-readable format.
Installation and execution
The exact commands depend on the runtime and package scripts in the repository. Use the commands defined by the project files and environment configuration.
1. Clone the repository
git clone <YOUR_REPOSITORY_URL>
cd <REPOSITORY_DIRECTORY>
2. Configure environment variables
Create the required environment file from the supplied example, if present:
cp .env.example .env
Configure the required model provider, credentials, service endpoints, and other settings documented by the project. Do not commit .env or secrets to source control.

On Windows PowerShell, use:
Copy-Item .env.example .env
3. Install dependencies
Install backend and frontend dependencies using the package managers and dependency files included in the repository.
4. Start the application
Run the backend and frontend using the start commands documented in their respective project configuration files.
5. Run a demonstration
Open the application, select or submit a demonstration incident, and follow the investigation from signal ingestion through the final diagnosis report.
Replace this section's generic instructions with the exact verified commands from the current repository before publishing the README.

Repository structure
The implementation is organized into the following logical areas. Names may differ according to the repository's actual directory structure.
PROMEUS/
├── backend/                 # API and agent orchestration
├── frontend/                # Incident intelligence dashboard
├── agents/                  # Detection, investigation and RCA agents
├── connectors/              # Read-only evidence-source adapters
├── data/                    # Demonstration incident data
├── tests/                   # Automated tests
├── docs/                    # Architecture and technical documentation
├── .env.example             # Environment configuration template
└── README.md
Refer to the actual repository tree for the implemented file and module names.
Hackathon scope
This submission focuses on:
Level 1 — Detection and Root Cause Diagnosis
- Incident ingestion and detection
- Failure classification and correlation
- Evidence collection and investigation
- Dependency and impact analysis
- Timeline reconstruction
- Root-cause diagnosis
- Confidence and uncertainty assessment
- Evidence-backed incident reporting
Explicitly outside the current scope
- Automatic remediation
- Production configuration changes
- Service restarts and deployments
- Automated rollback execution
- Level 2 remediation approval workflows
Project objective
PROMEUS transforms abnormal data-platform signals into evidence-backed incident diagnoses through a modular, agentic, and read-only investigation workflow.

It is designed to help technical teams understand what went wrong, locate the affected component, and determine why the incident occurred, while keeping operational decisions and control with human teams.
