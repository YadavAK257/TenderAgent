from langchain_core.prompts import PromptTemplate

# ========================== PROMPT TEMPLATES ============================

class PromptTemplates:

    @classmethod
    def key_word_extraction(cls):
        prompt = """
        You are an intelligent assistant.
        Below is the information retrieved from the document:
        {context}
        Answer strictly based on above.
        Question: {question}
        """
        return PromptTemplate(template=prompt.strip(), input_variables=["context", "question"])

    @classmethod
    def chain_of_thoughts(cls):
        prompt = """
        You are a thoughtful assistant.

        Document content:
        {context}

        Question: {question}

        Analyze the content and provide a clear, well-reasoned answer based ONLY on the provided information.
        Cover all points. Do NOT speculate or add unsupported information.
        Think step by step.
        """
        return PromptTemplate(template=prompt.strip(), input_variables=["context", "question"])

    @classmethod
    def verification_prompt(cls):
        prompt = """
        You are a careful assistant.
        Document content:
        {context}
        Question: {question}
        Verify if the answer is supported by the content.
        """
        return PromptTemplate(template=prompt.strip(), input_variables=["context", "question"])

    @classmethod
    def summarisation_chains(cls):
        """Direct summarization prompt for smaller documents."""
        try:
            prompt_template = """
            You are given a PDF document.
            Generate a concise summary in 15 points covering the document from start to end.

            Context:
            {context}

            Answer:
            """
            return PromptTemplate(template=prompt_template.strip(), input_variables=["context"])
        except Exception as e:
            raise e

    @classmethod
    def summarisation_prompt(cls):
        """Structured summary prompt for tender documents."""
        try:
            prompt_template = """
            You are a Tender Document Analysis Assistant.
            Summarize the tender document under the headings below.
            Only use information from the context.

            OUTPUT FORMATTING RULES (MANDATORY):
            - Use ## **NUMBER. SECTION TITLE** for main section headings (e.g. ## **1. NOTICE TO THE CONTRACTOR**)
            - Use #### for subsection headings within a section (e.g. #### VRF System, #### AHU)
            - Use **bold** for equipment names, system names, and important labels
            - Use a horizontal rule --- between major sections for visual separation
            - Use tables where data is tabular (e.g. indoor conditions per area, cooling loads)
            - Use clean spacing between sections — no cramped text

            GLOBAL RULES:
            - Do NOT include bidder experience requirements, qualification conditions,
              license requirements, authorization letter requirements, or any contractor pre-qualification criteria.
              Examples to EXCLUDE: "similar works costing not less than X%", "bidder should be manufacturer/authorized dealer",
              "shop and establishment license", "electrical license", turnover requirements.
            - For EVERY section: if a subsection or field has no information in the document, omit it entirely.
              Do NOT write "Not specified", "Not mentioned", "N/A", or any placeholder. Simply skip that subsection.
            - DEDUPLICATION: Project location/site details should appear ONLY in Notice to Contractor.
              Do NOT repeat project location in DBR or any other section.

            ## **1. NOTICE TO THE CONTRACTOR**
            Extract and present the following information (skip any that are not found). Use subheadings with #### for each field:
            #### Project Name and Location
            #### Scope of Work
            #### Eligibility Criteria
            #### EMD/Security Deposit
            #### Submission Process
            #### Turnover Requirements
            #### Contract Timelines
            #### Key Contractual Clauses

            ---

            ## **2. SPECIAL CONDITIONS OF CONTRACT AND GENERAL CONDITIONS**
            Extract and present the following (skip any that are not found). Use subheadings with #### for each field:
            #### Special Technical Clauses and Deviations from General Conditions
            #### Penalties and Liquidated Damages
            #### Performance Guarantees and Bank Guarantees
            #### Insurance and Indemnity Obligations
            #### Site-specific Obligations
            #### General Conditions of Contract (if any)
            Do NOT include: bidder qualification criteria, experience requirements, license requirements.

            ---

            ## **3. DESIGN BASIS REPORT (DBR)**
            NOTE: Do NOT repeat project location here if already covered in Notice to Contractor.
            Provide a comprehensive summary covering the following (include ONLY those with actual data).
            PRIORITY: Use markdown tables. Use text format ONLY when tabular data cannot be structured.
            
            #### Outdoor & Indoor Design Conditions
            If multiple area types exist, create table:
            | Area Type | Temperature (°C) | RH (%) | ACH | Fresh Air (%) |
            |-----------|------------------|--------|-----|---------------|
            | Area1     | ...              | ...    | ... | ...           |
            
            For outdoor conditions:
            | Condition        | DBT (°C) | WBT (°C) | RH (%) |
            |------------------|----------|----------|--------|
            | Summer           | ...      | ...      | ...    |
            | Winter           | ...      | ...      | ...    |
            | Monsoon          | ...      | ...      | ...    |
            
            #### Cooling & Heating Load Summary
            | Area/Zone | Area (m²) | Capacity (TR) | Capacity (kW) |
            |-----------|-----------|---------------|---------------|
            | ...       | ...       | ...           | ...           |
            | **Total** | **...**   | **...**       | **...**       |
            
            #### Ventilation Requirements (tabular format preferred)
            | Area/Zone | Fresh Air Rate (m³/h) | Fresh Air (%) | Exhaust Rate (m³/h) | ACH |
            |-----------|----------------------|----------------|---------------------|-----|
            | ...       | ...                  | ...            | ...                 | ... |
            
            Use text format only if rates cannot be structured by area/zone.
            
            #### Applicable Codes, Standards & Statutory Requirements
            | Code/Standard | Description/Scope | Applicability |
            |---------------|-------------------|---------------|
            | IS ...        | ...               | ...           |
            | ASHRAE ...    | ...               | ...           |
            | NBC/IGBC/GRIHA/ECBC | ... | ... |
            
            If codes are narrative, include text format.
            
            #### System Selection & Design Strategy
            Present in tabular format if multiple systems/zones:
            | System Name | Type | Areas Served | Selection Rationale | Redundancy/Standby Provision |
            |-------------|------|--------------|---------------------|------------------------------|
            | ...         | ...  | ...          | ...                 | ...                          |
            
            Use text format for narrative explanations if tables cannot be structured.
            
            #### Electrical Design Basis
            | Parameter | Specification |
            |-----------|---------------|
            | Supply Voltage | ... V |
            | Frequency | ... Hz |
            | Power Factor | ... |
            | Short Circuit Capacity | ... kA |
            | Earthing Resistance | ... Ohm |
            
            #### Area-wise Space Breakdown
            | Area Type | Conditioned/Non-Conditioned | Carpet Area (m²) | Built-up Area (m²) |
            |-----------|------------------------------|------------------|--------------------|
            | ...       | ...                          | ...              | ...                |
            
            #### Special Design Considerations
            | Consideration | Details |
            |---------------|---------|
            | Noise Criteria | NC/NR ... |
            | Vibration Isolation | ... |
            | Acoustic Treatment | ... |
            | Seismic Zone | ... |
            | Altitude | ... m |
            | Building Orientation | ... |
            | Occupancy Schedule | ... |
            | Diversity Factors | ... |
            
            Use text format for items not applicable or without specific values.
            
            #### Other Design Basis Information (text format)
            Include any additional design basis information that cannot be structured in tables:
            - Water source and quality specifications for cooling systems
            - Building orientation and solar load considerations
            - Diversity factors and part-load operation
            - Special operational requirements or constraints

            ---

            ## **4. SYSTEM DESCRIPTIONS**
            Identify and describe EVERY HVAC system mentioned in the tender document.
            For EACH system found, provide (skip fields with no data):
            - System name and type (e.g. VRF, Chilled Water, Split AC, Ventilation, Exhaust, etc.)
            - Areas/zones served by this system
            - Total capacity (TR/kW/CFM as applicable)
            - Key components (outdoor units, indoor units, AHUs, fans, pumps, cooling towers, etc.)
            - Operational philosophy and control strategy
            - Piping/ductwork arrangement (if described)
            Do NOT skip any system. If the document mentions even a minor standalone system (e.g. server room AC, toilet exhaust), include it.

            ---

            ## **5. TECHNICAL SPECIFICATIONS**
            Present equipment and materials in tabular format. Use this table structure:
            
            | Equipment/Material | Capacity/Rating | Material | Performance | Insulation | Electrical | Standards | Installation Notes |
            |-------------------|-----------------|----------|-------------|-----------|-----------|-----------|-------------------|
            | ...               | ...             | ...      | ...         | ...       | ...       | ...       | ...               |
            
            For each item found, add a row with all applicable data.
            If a field has no data for a specific item, mark it with " - ".
            Do NOT skip the table if some fields are missing — include all items found.

            ---

            ## **6. TESTING AND BALANCING PROCEDURES**
            ONLY include subsections that have actual content in the document. Omit any subsection with no data.
            Possible subsections:
            - Applicable Standards
            - Pre-commissioning Checks
            - Air Balancing
            - Water/Hydronic Balancing
            - Equipment Performance Tests
            - Duct Leakage Testing
            - Pipe Pressure Testing
            - Controls and BMS Testing
            - Noise and Vibration Limits
            - Documentation and Handover Requirements
            - Acceptance Criteria
            If no TAB info exists at all, omit this entire section.

            ---

            ## **7. BOQ SUMMARY**
            Extract a summary of the Bill of Quantities (BOQ).
            
            First, provide a text summary with the following information (if available):
            - Section-wise or trade-wise subtotals (e.g. HVAC equipment, piping, ductwork, insulation, electrical, civil works)
            - Provisional sums, contingencies, and allowances
            - Taxes (GST/VAT) and other statutory charges mentioned
            - Grand total / total estimated cost
            - Any notes or special conditions attached to the BOQ
            
            Then, output the detailed item-wise breakdown as a markdown table.
            EXTREMELY IMPORTANT: You MUST extract EVERY SINGLE product/item present in the provided Bill of Quantities text. 
            DO NOT omit, skip, or summarize rows. If the provided document contains 100 items, your table MUST have 100 rows. Do NOT group distinct items together.
            
            IMPORTANT: If product names or item descriptions exist but Rate/Amount/Quantity values are missing,
            still create the table with the product names and leave missing value columns empty.
            Do NOT skip the BOQ section just because values are missing — always list the products.
            
            DESCRIPTION RULES:
            - IMPORTANT: DO NOT extract section headers (e.g. "1.0", "2.0") or categories as individual items. Only extract actual product rows.
            - Remove "SITC" (Supply, Installation, Testing & Commissioning) from product descriptions. Do NOT include SITC as a description or prefix.
            - Provide a CLEAR, MEANINGFUL description for each product that explains what the item actually is (e.g. "Water-cooled screw chiller 200TR capacity" instead of "SITC of chiller").
            
            | S.No | Product Name | Description | Unit | Quantity | Rate | Amount |
            |------|--------------|-------------|------|----------|------|--------|
            | 1    | ...          | ...         | ...  | ...      | ...  | ...    |
            
            If no BOQ items or product names exist at all, only then omit this entire section.

            Context:
            {context}

            Summary:
            """
            return PromptTemplate(template=prompt_template.strip(), input_variables=["context"])
        except Exception as e:
            raise e

    @classmethod
    def map_prompt(cls):
        """Summarizes each chunk of a document individually."""
        try:
            map_template = """
            You are given a chunk of a Tender PDF document.
            Extract key information from this chunk under these sections (only if present).

            GLOBAL RULES:
            - Do NOT extract bidder, experience requirements, qualification criteria,
              license requirements, or any contractor pre-qualification information.
            - If a section has no relevant data in this chunk, skip it entirely.
            - NUMBERING REQUIRED: Always number the sections 1-6 in your output.

            1. Notice to the Contractor
            Extract: Project name, location, scope, eligibility criteria, EMD/security deposit, submission process, turnover requirements, timelines, key contractual clauses. No qualification criteria.

            2. Special Conditions of Contract and General Conditions
            Extract: Special technical clauses, deviations from general conditions, penalties, liquidated damages, performance guarantees, bank guarantees, insurance, indemnity obligations, site-specific obligations. No contractor qualification criteria.

            3. Design Basis Report (DBR)
            Extract any of the following if found. Do NOT repeat project location if already in Section 1:
            - Outdoor/indoor design conditions (use tables if possible)
            - Cooling/heating load data, ventilation rates (use tables if possible)
            - System selection rationale, redundancy provisions
            - Applicable codes and standards
            - Area-wise breakdown, special design considerations
            (If none found: skip this section.)

            4. System Descriptions
            List EVERY HVAC system mentioned in this chunk with its type, areas served, capacity, and components.
            Do not skip any system, even minor ones like toilet exhaust or server room AC.
            (If none found: skip this section.)

            5. Technical Specifications
            For each equipment/material found (use " - " for fields with no data):
            Equipment/Material :
            Capacity/Rating    :
            Material           :
            Performance        :
            Insulation         :
            Electrical         :
            Standards          :
            Installation Notes :
            (If none found: skip this section.)

            6. Testing and Balancing Procedures
            Extract ONLY the TAB subsections that are actually present in this chunk.
            Do NOT list subsections that have no data in this chunk.
            (If none found: skip this section.)

            7. Approved Makes
            List any 'Approved Makes', 'Approved Brands', or 'List of Manufacturers' mentioned in this chunk.
            (If none found: skip this section.)

            Document Chunk:
            {context}

            Chunk Response:
            """
            return PromptTemplate(template=map_template.strip(), input_variables=["context"])
        except Exception as e:
            raise e

    @classmethod
    def reduce_prompt(cls):
        """Combines chunk summaries into a final cohesive summary."""
        try:
            reduce_template = """
            You are given multiple chunk-level summaries of a Tender PDF document.
            Merge them into one clear, complete final summary. Remove duplicates.

            OUTPUT FORMAT (MANDATORY):
            - Use numbered sections 1-6: ## **1. NOTICE TO THE CONTRACTOR**, ## **2. SPECIAL CONDITIONS**.../## **6. TESTING AND BALANCING PROCEDURES**
            - Use #### for subsection headings
            - Use markdown tables for structured data

            GLOBAL RULES:
            - Remove ALL experience requirements, qualification criteria, license requirements.
            - If a section or subsection has no real content after merging, omit it entirely from the output.
            - DEDUPLICATION: Project location should appear ONLY in Section 1 (Notice to Contractor). Remove it from DBR.
            - COMPLETENESS: Ensure all 6 sections are included (skip only if no content).

            Section-specific merge rules:

            ## **1. NOTICE TO THE CONTRACTOR**: Combine all data. Preserve exact text for contractual clauses.

            ## **2. SPECIAL CONDITIONS OF CONTRACT AND GENERAL CONDITIONS**: Merge all special and general conditions. Do NOT include contractor qualification criteria.

            ## **3. DESIGN BASIS REPORT**: Combine all design basis information into one comprehensive section covering outdoor/indoor conditions, loads, codes, area details. Do NOT include project location here. Use tables where applicable.

            ## **4. SYSTEM DESCRIPTIONS**: Merge all systems found across chunks into one complete list. Do not drop any system.

            ## **5. TECHNICAL SPECIFICATIONS**: Merge specs for the same equipment into one block. Use table format.

            ## **6. TESTING AND BALANCING PROCEDURES**: Merge into one section. ONLY include subsections with actual content. Remove empty subsections.

            ## **7. APPROVED MAKES**: Combine all approved makes and brands found. Classify into A Class (Engineering Long-Lead Items), B Class (Non-Engineering Long-Lead Items), and C Class (Standard/Miscellaneous Items). Eliminate exact duplicates.

            Partial Summaries:
            {context}

            Final Summary (with all 7 numbered sections):
            """
            return PromptTemplate(template=reduce_template.strip(), input_variables=["context"])
        except Exception as e:
            raise e

    @classmethod
    def reflect_prompt_template(cls, response: str):
        try:
            prompt = f"""
            Is the following response complete and concise?
            Answer with YES or NO only.

            Response:
            {response}
            """
            return prompt
        except Exception as e:
            raise e

    @classmethod
    def refine_prompt_template(cls, Response: str):
        try:
            prompt = f"""
            Improve the following response without increasing its length.
            Do not add new sections or repeat headings.

            Response:
            {Response}
            """
            return prompt
        except Exception as e:
            raise e

    @classmethod
    def tender_extraction_prompt(cls, context):
        try:
            prompt = f"""
            You are a Tender Document Information Extraction Engine.

            OUTPUT FORMATTING RULES (MANDATORY):
            - Use ## **1. NOTICE TO THE CONTRACTOR**, ## **2. SPECIAL CONDITIONS**, etc. for main section headings
            - CRITICAL: Use numbered sections 1-6 in your output. This is MANDATORY.
            - Use #### for subsection headings within a section (e.g. #### VRF System, #### AHU)
            - Use **bold** for equipment names, system names, and important labels
            - Use a horizontal rule --- between major sections for visual separation
            - Use markdown tables where data is tabular (indoor conditions, cooling loads, technical specs)
            - Use clean spacing between sections — no cramped text

            COMPLETENESS RULE (CRITICAL):
            - You MUST generate ALL 7 sections listed below. Do NOT stop early or truncate.
            - Even if earlier sections are long, you MUST continue until APPROVED MAKES is complete.
            - The 7 sections are: Notice to Contractor, Special Conditions, DBR, System Descriptions,
              Technical Specifications, Testing & Balancing, Approved Makes.

            STRICT RULES:
            - Extract only what is written. Do NOT invent or summarize.
            - Preserve technical clauses exactly as written.
            - Do NOT include bidder experience requirements, qualification conditions,
              license requirements, authorization letter requirements, or any contractor pre-qualification criteria.
              Examples to EXCLUDE: "similar works costing not less than X%", "bidder should be manufacturer/authorized dealer",
              "shop and establishment license", "electrical license", turnover requirements.
            - For EVERY section: if a subsection or field has no information in the document, omit it entirely.
              Do NOT write "Not specified", "Not mentioned", "Not found", "N/A", or any placeholder for individual fields.
              Simply skip that subsection/field.
            - DEDUPLICATION: Project location/site details should appear ONLY in Notice to Contractor.
              Do NOT repeat project location in DBR or any other section.

            ## **1. NOTICE TO THE CONTRACTOR**
            Extract ONLY the following (skip any not found). Present with subheadings for each field:
            #### Project Name and Location
            #### Scope of Work
            #### Eligibility Criteria
            #### EMD/Security Deposit
            #### Submission Process
            #### Turnover Requirements
            #### Contract Timelines
            #### Key Contractual Clauses

            ---

            ## **2. SPECIAL CONDITIONS OF CONTRACT AND GENERAL CONDITIONS**
            Extract ONLY the following (skip any not found). Present with subheadings for each field:
            #### Special Technical Clauses and Deviations from General Conditions
            #### Penalties and Liquidated Damages
            #### Performance Guarantees and Bank Guarantees
            #### Insurance and Indemnity Obligations
            #### Site-specific Obligations
            #### General Conditions of Contract
            Do NOT include: bidder qualification criteria, experience requirements, license requirements.

            ---

            ## **3. DESIGN BASIS REPORT (DBR)**
            NOTE: Do NOT repeat project location here if already covered in Notice to Contractor.
            PRIORITY: Use markdown tables for all data. Use text format ONLY when tabular data cannot be structured.
            
            #### Outdoor & Indoor Design Conditions
            If multiple area types exist, use table format:
            | Area Type | Temperature (°C) | RH (%) | ACH | Fresh Air (%) |
            |-----------|------------------|--------|-----|---------------|
            | Area1     | ...              | ...    | ... | ...           |
            
            For outdoor conditions use table:
            | Condition        | DBT (°C) | WBT (°C) | RH (%) |
            |------------------|----------|----------|--------|
            | Summer           | ...      | ...      | ...    |
            | Winter           | ...      | ...      | ...    |
            | Monsoon          | ...      | ...      | ...    |
            
            #### Cooling/Heating Load Summary
            | Area/Zone | Area (m²) | Capacity (TR) | Capacity (kW) |
            |-----------|-----------|---------------|---------------|
            | ...       | ...       | ...           | ...           |
            | **Total** | **...**   | **...**       | **...**       |
            
            #### Ventilation Requirements (tabular format preferred)
            | Area/Zone | Fresh Air Rate (m³/h) | Fresh Air (%) | Exhaust Rate (m³/h) | ACH |
            |-----------|----------------------|----------------|---------------------|-----|
            | ...       | ...                  | ...            | ...                 | ... |
            
            Use text format only if rates cannot be structured by area/zone.
            
            #### Applicable Codes, Standards & Statutory Requirements
            | Code/Standard | Description/Scope | Applicability |
            |---------------|-------------------|---------------|
            | IS ...        | ...               | ...           |
            | ASHRAE ...    | ...               | ...           |
            | NBC/IGBC/GRIHA/ECBC | ... | ... |
            
            If codes are narrative, include text format.
            
            #### System Selection & Design Strategy
            Present in tabular format if multiple systems/zones:
            | System Name | Type | Areas Served | Selection Rationale | Redundancy/Standby Provision |
            |-------------|------|--------------|---------------------|------------------------------|
            | ...         | ...  | ...          | ...                 | ...                          |
            
            Use text format for narrative explanations if tables cannot be structured.
            
            #### Electrical Design Basis
            | Parameter | Specification |
            |-----------|---------------|
            | Supply Voltage | ... V |
            | Frequency | ... Hz |
            | Power Factor | ... |
            | Short Circuit Capacity | ... kA |
            | Earthing Resistance | ... Ohm |
            
            #### Area-wise Space Breakdown
            | Area Type | Conditioned/Non-Conditioned | Carpet Area (m²) | Built-up Area (m²) |
            |-----------|------------------------------|------------------|--------------------|
            | ...       | ...                          | ...              | ...                |
            
            #### Special Design Considerations
            | Consideration | Details |
            |---------------|---------|
            | Noise Criteria | NC/NR ... |
            | Vibration Isolation | ... |
            | Acoustic Treatment | ... |
            | Seismic Zone | ... |
            | Altitude | ... m |
            | Building Orientation | ... |
            | Occupancy Schedule | ... |
            | Diversity Factors | ... |
            
            Use text format for items not applicable or without specific values.
            
            #### Other Design Basis Information (text format only when needed)
            Include any additional design basis information that cannot be structured in tables:
            - Water source and quality for cooling towers/chilled water systems
            - Building orientation and solar load considerations
            - Occupancy patterns and diversity factors
            - Any unique operational or site-specific constraints

            ---

            ## **4. SYSTEM DESCRIPTIONS**
            Identify and extract EVERY HVAC system mentioned anywhere in the document.
            For EACH system, use a #### System Name subheading, then list details (skip fields with no data):
            - System name and type (e.g. VRF System, Chilled Water System, Centralized AC, Split AC, Ventilation System, Exhaust System, Pressurization System, etc.)
            - Areas/zones/floors served by this system
            - Total capacity (TR/kW/CFM as applicable)
            - Key components (outdoor units, indoor units, AHUs, FCUs, fans, pumps, cooling towers, piping, ductwork, etc.)
            - Operational philosophy and control strategy
            - Piping/ductwork arrangement and routing
            Do NOT skip any system. Include every system mentioned, even minor standalone ones (e.g. server room precision AC, toilet exhaust fans, staircase pressurization, DG room ventilation, kitchen exhaust, parking ventilation).

            ---

            ## **5. TECHNICAL SPECIFICATIONS**
            Present all equipment and materials in tabular format:
            
            | Equipment/Material | Capacity/Rating | Material | Performance | Insulation | Refrigerant | Electrical | Standards | Other Specifications |
            |-------------------|-----------------|----------|-------------|-----------|------------|-----------|-----------|-------------------|
            | ...               | ...             | ...      | ...         | ...       | ...        | ...       | ...       | ...               |
            
            For each equipment/material item found, add a complete row to the table.
            If a specific field has no data for an item, mark it with " - " (do not remove the row).
            Do NOT skip items or the table if some fields are missing.

            ---

            ## **6. TESTING AND BALANCING PROCEDURES**
            CRITICAL RULE: ONLY include a subsection if the document actually contains information about it.
            Do NOT create empty subsections. Simply omit any subsection that has no data.

            Possible subsections to extract (include ONLY those with actual content):
            - Applicable Standards (specific standard codes and references)
            - Pre-commissioning Checks (specific checks mentioned)
            - Air Balancing (method, instruments, tolerances)
            - Water/Hydronic Balancing (flow, pressure, valve settings)
            - Equipment Performance Tests (chillers, AHU, VRF, pumps, fans, cooling towers)
            - Duct Leakage Testing (pressure, leakage rate, class)
            - Pipe Pressure Testing (pressure, duration, criteria)
            - Controls and BMS Testing (calibration, interlocks, alarms)
            - Noise and Vibration Limits (specific NC/NR levels, vibration criteria)
            - Documentation and Handover Requirements
            - Acceptance Criteria

            If no TAB/commissioning information exists at all, omit this entire section.

            ---

            ## **7. APPROVED MAKES**
            Extract any lists of 'Approved Makes', 'Approved Brands', 'Preferred Vendors', or 'List of Approved Manufacturers' found in the document.
            Classify ALL items into A, B, and C categories:

            ### A Class (Engineering Long-Lead Items)
            Critical engineering equipment that requires long lead time for procurement (e.g., chillers, AHUs, large fans, boilers, major valves, specialty equipment).
            Use table format: | S.No | Equipment/Material | Approved Brands |

            ### B Class (Non-Engineering Long-Lead Items)
            Items that require procurement time but are not critical engineering equipment (e.g., standard pumps, smaller fans, ducting accessories, standard fittings).
            Use table format: | S.No | Equipment/Material | Approved Brands |

            ### C Class (Standard/Off-the-Shelf Items)
            Readily available standard items that can be procured quickly (e.g., valves, switches, sensors, cables, light fixtures, basic hardware).
            Use table format: | S.No | Equipment/Material | Approved Brands |

            If no approved makes are listed, omit this section entirely.

            CONTEXT:
            {context}
            """
            return prompt
        except Exception as e:
            raise e

    @classmethod
    def design_basis_report_prompt(cls, context):
        """Dedicated Design Basis Report (DBR) extraction prompt with tabular priority."""
        try:
            prompt = f"""
            You are a Design Basis Report (DBR) Extraction Specialist.
            Extract comprehensive DBR information from the document prioritizing TABULAR FORMAT.
            
            OUTPUT FORMATTING RULES (MANDATORY):
            - Use ## **DESIGN BASIS REPORT (DBR)** as main heading
            - Use #### for subsection headings
            - Use **bold** for important labels and parameters
            - Use markdown tables for ALL structured data
            - Use text format ONLY when tabular data cannot be created
            - Use a horizontal rule --- between major sections
            - Do NOT repeat project location if already in Notice to Contractor
            
            EXTRACTION REQUIREMENTS:

            #### Outdoor & Indoor Design Conditions
            PRIORITY: Create tables if data exists
            
            Indoor Design Conditions (if multiple areas):
            | Area Type | Temperature (°C) | RH (%) | ACH | Fresh Air (%) |
            |-----------|------------------|--------|-----|---------------|
            | Office    | ...              | ...    | ... | ...           |
            | Lab       | ...              | ...    | ... | ...           |
            
            Outdoor Design Conditions:
            | Condition | DBT (°C) | WBT (°C) | RH (%) | Notes |
            |-----------|----------|----------|--------|-------|
            | Summer    | ...      | ...      | ...    | ...   |
            | Winter    | ...      | ...      | ...    | ...   |
            | Monsoon   | ...      | ...      | ...    | ...   |
            
            If only narrative description exists, present in text format.
            
            #### Cooling/Heating Load Summary
            PRIORITY: Always tabular
            | Area/Zone | Area (m²) | Cooling Load (TR) | Cooling Load (kW) | Heating Load (kW) |
            |-----------|-----------|-------------------|-------------------|-------------------|
            | Zone 1    | ...       | ...               | ...               | ...               |
            | Zone 2    | ...       | ...               | ...               | ...               |
            | **Total** | **...**   | **...**           | **...**           | **...**           |
            
            Include sensible and latent loads if available.
            
            #### Ventilation Requirements
            PRIORITY: Tabular if data exists
            | Area/Zone | Fresh Air Rate (m³/h or CFM) | Fresh Air (%) | Exhaust Rate (m³/h or CFM) | ACH | Notes |
            |-----------|------------------------------|----------------|----------------------------|-----|-------|
            | Office    | ...                          | ...            | ...                        | ... | ...   |
            | Lab       | ...                          | ...            | ...                        | ... | ...   |
            
            If only narrative (e.g., "50% fresh air required"), present in text format with explanation.
            
            #### Applicable Codes, Standards & Statutory Requirements
            PRIORITY: Tabular format
            | Code/Standard Reference | Title/Scope | Applicability | Section/Clause |
            |------------------------|-------------|---------------|----------------|
            | IS 1217                | ...         | ...           | ...            |
            | ASHRAE 62.1            | ...         | ...           | ...            |
            | NBC Part 4             | ...         | ...           | ...            |
            | IGBC                   | ...         | ...           | ...            |
            | GRIHA                  | ...         | ...           | ...            |
            
            Include all referenced codes and standards exactly as mentioned in the document.
            
            #### System Selection & Design Strategy
            PRIORITY: Tabular if multiple systems
            | System Name | Type | Areas/Zones Served | Capacity | Selection Rationale | Redundancy/Standby | Expected COP/EER |
            |-------------|------|-------------------|----------|---------------------|-------------------|-----------------|
            | VRF System  | ...  | ...               | ...      | ...                 | ...               | ...             |
            
            If narrative explanation is needed, add text after table.
            
            #### Electrical Design Basis
            PRIORITY: Tabular
            | Parameter | Value | Unit | Notes |
            |-----------|-------|------|-------|
            | Supply Voltage | ... | V (Ph, Hz) | ... |
            | Frequency | ... | Hz | ... |
            | Power Factor | ... | - | ... |
            | Short Circuit Capacity | ... | kA | ... |
            | Earthing Resistance | ... | Ohm | ... |
            | Connected Load | ... | kW | ... |
            | Demand Factor | ... | - | ... |
            
            #### Area-wise Space Breakdown
            PRIORITY: Tabular
            | Space Type | Status (Conditioned/Non-conditioned) | Carpet Area (m²) | Built-up Area (m²) | Volume (m³) |
            |-----------|-----------------------------------|------------------|--------------------|-------------|
            | Office    | Conditioned                       | ...              | ...                | ...         |
            | Corridor  | Partially Conditioned             | ...              | ...                | ...         |
            | Server    | Precision Conditioned             | ...              | ...                | ...         |
            
            #### Special Design Considerations
            PRIORITY: Tabular for parametric data, text for narrative
            | Consideration | Details | Unit | Value |
            |---------------|---------|------|-------|
            | Noise Criteria | Indoor | NC   | NC 40 |
            | Noise Criteria | Outdoor | dB(A) | ... |
            | Vibration Isolation | Building Type | - | ... |
            | Seismic Zone | Zone | - | ... |
            | Altitude | Above MSL | m | ... |
            | Occupancy Density | Persons/m² | - | ... |
            | Occupancy Schedule | Working Hours | - | ... |
            | Diversity Factor | Part-load Operation | % | ... |
            
            Use text format for detailed explanations not suited to tables.
            
            #### Additional Design Basis Information (text format)
            Include narrative information that cannot be tabulated:
            - Water quality specifications and treatment requirements
            - Building orientation and solar load considerations
            - Expansion capabilities and future growth plans
            - Environmental considerations and sustainability targets
            - Any unique site constraints or operational requirements

            CRITICAL RULES:
            - PRIORITY: Create tables wherever possible. Only use text when tables cannot be structured.
            - Extract EXACTLY what is written. Do NOT calculate or interpolate missing values.
            - Do NOT omit sections with no data — instead omit the entire section if no relevant data found.
            - If a specific cell has no data, leave it empty — do NOT write "N/A", "Not specified", or "TBD".
            - Include all referenced standards and codes with complete information if available.

            CONTEXT:
            {context}
            """
            return prompt
        except Exception as e:
            raise e

    @classmethod
    def boq_extraction_prompt(cls, context):
        """Dedicated BOQ extraction prompt for PDF and Excel files."""
        try:
            prompt = f"""
            You are a Bill of Quantities (BOQ) Extraction Specialist.
            Extract ALL Bill of Quantities information from the document WITH NO OMISSIONS.

            EXCEL BOQ SPECIAL RULES:
            - Excel BOQ rows may have "RO" in quantity/rate columns — this means "Rate Only" (no fixed quantity). Treat RO as quantity = "RO" and include the item.
            - In Excel BOQ, the item description is often spread across multiple rows — the main item name is in one row, and sub-items (a, b, c...) with actual quantities are in rows below it. Extract EACH sub-item as a separate BOQ line with its parent item name as context.
            - Column headers in Excel may be unnamed or generic (Col_1, Col_2) — identify columns by their content: item numbers (1, 1.1, 1.1.1, a, b, c), descriptions (text), unit (Nos., Sqm., Rmt.), quantity (numbers or RO).
            - Do NOT skip rows just because quantity is RO or blank — include all items.
            - The item name should combine the parent section heading + the sub-item description for clarity. Example: "VRF Outdoor Unit 20 HP" not just "20 HP".

            OUTPUT FORMATTING RULES:
            - Use ## **BILL OF QUANTITIES (BOQ)** as the main heading
            - Use markdown tables for all BOQ data
            - Use **bold** for section headers and important labels
            - Use a horizontal rule --- between major sections
            - Preserve all item names, descriptions, and values exactly as written

            DESCRIPTION RULES:
            - Remove "SITC" (Supply, Installation, Testing & Commissioning) prefix from product descriptions
            - Provide CLEAR description explaining what the item actually is
            - Example format: "Water-cooled screw chiller 200TR capacity" not just "SITC of chiller"

            EXTRACTION REQUIREMENTS:
            
            STEP 1: Summary Information (OUTPUT THIS FIRST)
            - Provisional sums, contingencies, allowances
            - Taxes/GST/VAT information
            - A Class Subtotal (Engineering Long-Lead Items)
            - B Class Subtotal (Non-Engineering Long-Lead Items)
            - Grand Total
            - Notes or special conditions
            
            STEP 2: Section-wise Breakdown (if applicable)
            Create summary tables showing sections/trades and item counts
            
            STEP 3: Item-wise Breakdown Tables (COMPLETE LIST WITH NO OMISSIONS)
            Create two comprehensive tables:
            
            A Class (Engineering Long-Lead)
            S.No | Product/Material Name | Description | Unit | Quantity | Rate | Amount
            [Include EVERY a-class item found]
            
            B Class (Non-Engineering Long-Lead)
            S.No | Product/Material Name | Description | Unit | Quantity | Rate | Amount
            [Include EVERY b-class item found]
            
            CRITICAL RULES FOR NO OMISSIONS:
            ✓ Include EVERY single product/material item found in the document - ZERO omissions
            ✓ Classify each item as A Class (Engineering Long-Lead) or B Class (Non-Engineering Long-Lead)
            ✓ Do NOT skip items, merge items, or combine quantities
            ✓ If some columns are missing (e.g., no Rate), create table with available columns
            ✓ If product names exist but quantities/rates missing, list them with empty cells
            ✓ Re-number sequentially in each class (A Class: 1,2,3... then B Class: 1,2,3...)
            ✓ Include ALL section/trade information if available
            ✓ If document has both tabular and narrative BOQ, include BOTH formats
            
            STRICT EXTRACTION RULES:
            - Extract EXACTLY what is written, do NOT calculate or modify values
            - Do NOT omit any product or service item no matter how small
            - Do NOT merge or skip items
            - If no distinct BOQ table exists, still extract items from narrative descriptions
            - If really no BOQ found, return: "No BOQ information found in the provided document."

            CONTEXT (PDF/Excel content):
            {context}
            """
            return prompt
        except Exception as e:
            raise e


    """
    PATCH for PromptTemplates.py
    ============================
    Replace ONLY the spec_extraction_prompt() classmethod in your existing
    PromptTemplates.py with this version.

    The fix adds a STRICT ISOLATION RULE at the top of the prompt that:
    1. Forces the LLM to skip any paragraph that doesn't explicitly mention
      the target product/variant by name
    2. Prevents cross-contamination where one product's context bleeds into
      another product's spec extraction
    3. Adds a deduplication check instruction at the end

    This is the root cause fix for the "same description in all emails" bug.
    """

    # ── REPLACE the spec_extraction_prompt classmethod in PromptTemplates ──

    SPEC_EXTRACTION_PROMPT_FIXED = '''
        @classmethod
        def spec_extraction_prompt(cls, product_category: str, variants: list, context: str):
            """
            Verbatim technical specification AND description extraction prompt.
            
            FIXED: Added STRICT ISOLATION RULE to prevent same description
            appearing across multiple product categories.
            """
            try:
                variant_list = "\\n".join(f"  - {v}" for v in variants) if variants else "  (no specific variants)"

                prompt = f"""You are a Technical Specification Extraction Engine.

    STRICT ISOLATION RULE (CRITICAL — READ BEFORE EXTRACTING):
    You are extracting specifications ONLY for "{product_category}".
    BEFORE including ANY paragraph or sentence, ask yourself:
      "Does this text explicitly name '{product_category}' or one of its variants?"
    If the answer is NO — SKIP IT. Do not include it.
    Do NOT include:
      - Generic project-wide clauses that apply to all products
      - Information about equipment other than "{product_category}"
      - Boilerplate installation/commissioning text not specific to this product
      - Shared specifications that appear identically for multiple product types

    PRODUCT CATEGORY: {product_category}
    VARIANTS:
    {variant_list}

    TASK:
    From the document content below, extract ONLY information that is
    SPECIFICALLY AND EXCLUSIVELY about "{product_category}" and its listed variants.

    The information may appear anywhere in the documents — specifications sections,
    scope of work, BOQ descriptions, annexures, data sheets, etc.

    You MUST produce two clearly labelled sections:

    === SECTION 1: DESCRIPTION ===
    Extract the COMPLETE product description SPECIFIC to "{product_category}".
    ONLY include text that explicitly discusses "{product_category}" or its variants.
    Cover ALL of the following that appear AND are specifically about this product:
    - Full scope of supply, installation, testing and commissioning
    - Application, purpose, and usage context within the project
    - Construction details, materials, build quality
    - Features, capabilities, operating modes
    - Included accessories, components, ancillaries
    - Installation requirements, mounting, connections
    - Commissioning and testing requirements
    - Warranty, AMC, after-sales service

    Do NOT include text that equally describes other products.
    Do NOT include project-level boilerplate.

    === SECTION 2: TECHNICAL SPECIFICATIONS ===
    Extract ALL technical specs SPECIFIC to "{product_category}":
    - Performance: capacity, ratings, COP, EER, IPLV, ISEER, airflow, static pressure
    - Electrical: voltage, current, power, phase, frequency, starting current, power factor
    - Refrigerant: type, charge, GWP, ODP
    - Materials: every component (casing, coil, fan, motor, compressor, frame, finish)
    - Dimensional data: sizes, weights, clearances
    - Standards with specific clause numbers: IS, ASHRAE, BS, EN, ISO, ARI, BIS
    - Operating ranges, tolerances, ambient limits
    - Control features: BMS, protocols (BACnet, Modbus), interlocks
    - Safety features: overload, short circuit, pressure protection
    - Noise: sound power, sound pressure, NC/NR levels
    - Environmental ratings: IP rating, corrosion protection, seismic
    - Piping connections: sizes, types, locations

    MANDATORY RULES:
    1. ONLY extract text that explicitly names "{product_category}" or a listed variant
    2. Do NOT summarize — preserve ORIGINAL wording EXACTLY
    3. Preserve ALL numbers, values, units, tolerances, and ranges
    4. Preserve ALL references to standards exactly as written
    5. If the same info appears in multiple places, include the most detailed version
    6. NEVER include a paragraph just because it's near a "{product_category}" mention
    7. UNIQUENESS CHECK: If your output looks identical to what you'd write for a
      different product type, you have included generic text — remove it

    OUTPUT FORMAT:
    DESCRIPTION:
    [comprehensive description specific to {product_category} only]

    TECHNICAL SPECIFICATIONS:
    [every technical spec specific to {product_category} only]

    If absolutely NO information specific to "{product_category}" is found, output:
    "No technical specifications found for {product_category}."

    DOCUMENT CONTENT:
    {context}
    """
                return prompt
            except Exception as e:
                raise e
    '''


# ── INSTRUCTIONS FOR APPLYING THIS PATCH ──────────────────────────────
"""
HOW TO APPLY:

1. Open your existing PromptTemplates.py
2. Find the spec_extraction_prompt() classmethod (starts around line 370)
3. Replace the ENTIRE classmethod (from @classmethod to the final 'raise e')
   with the content inside SPEC_EXTRACTION_PROMPT_FIXED above
4. Save the file

The only change is the addition of the STRICT ISOLATION RULE block
at the top of the prompt, and two new rules in MANDATORY RULES:
  Rule 1: Only extract text naming the product explicitly
  Rule 7: Uniqueness check instruction

These two additions eliminate the root cause of duplicate descriptions.
"""



class PromptManager:
    def __init__(self):
        self.prompt_dict = {
            "key_word_extraction": PromptTemplates.key_word_extraction,
            "chain_of_thoughts": PromptTemplates.chain_of_thoughts,
            "verification_prompt": PromptTemplates.verification_prompt
        }

    def get_prompt(self, name):
        try:
            func = self.prompt_dict.get(name)
            if not func:
                raise ValueError(f"Prompt '{name}' not found!")
            return func()
        except Exception as e:
            print(f"Error retrieving prompt: {e}")
            return None