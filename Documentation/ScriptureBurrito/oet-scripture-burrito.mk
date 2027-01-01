# Include from OpenEnglishTranslation--OET/scripts/makefile, after USFM_sentinel.
# Copy the metadata, attribution and extra-ingredients JSON into scripts/sb/.
# Install/use the current BOS checkout in the OET uv environment.

SB_metadata_dir ?= sb
SB_output_dir ?= ../exportedFiles/ScriptureBurrito
SB_schema ?= $(SB_metadata_dir)/spec-1.0.0/schema/metadata.schema.json
SB_version ?= 1.0.0
SB_BOS_dir ?= ../../BibleOrgSys
SB_run ?= $(UVrun) --with jsonschema python -m BibleOrgSys.Apps.Bible2ScriptureBurrito
SB_revision ?= $(shell git describe --always --dirty)
SB_timestamp ?= $(shell date -u +%Y-%m-%dT%H:%M:%SZ)

SB_inputs := $(USFM_sentinel) $(wildcard ../exportedFiles/cleanedUSFM/LiteralVersion/*.USFM) \
             $(wildcard ../exportedFiles/cleanedUSFM/ReadersVersion/*.USFM)
SB_code := $(SB_BOS_dir)/BibleOrgSys/Formats/ScriptureBurritoBible.py \
           $(SB_BOS_dir)/BibleOrgSys/BibleWriter.py \
           $(SB_BOS_dir)/BibleOrgSys/Apps/Bible2ScriptureBurrito.py
SB_metadata := $(SB_metadata_dir)/OET-LV.metadata.json $(SB_metadata_dir)/OET-RV.metadata.json \
               $(SB_metadata_dir)/OET-extra-ingredients.json $(SB_metadata_dir)/OET-COPYRIGHT.txt
SB_schema_files := $(SB_schema) $(wildcard $(dir $(SB_schema))*.json) $(wildcard $(dir $(SB_schema))scripture/*.json)
SB_archives := $(SB_output_dir)/OET-LV-SB.zip $(SB_output_dir)/OET-RV-SB.zip

.PHONY: scripture-burrito
scripture-burrito: $(SB_archives)
# Rebuild when requested, including when only revision/timestamp changes.
.PHONY: scripture-burrito-force
scripture-burrito-force:
$(SB_archives): scripture-burrito-force

$(SB_output_dir)/OET-LV-SB.zip: $(SB_inputs) $(SB_code) $(SB_metadata) $(SB_schema_files)
	@$(SB_run) ../exportedFiles/cleanedUSFM/LiteralVersion \
		--metadata $(SB_metadata_dir)/OET-LV.metadata.json \
		--extra-ingredients $(SB_metadata_dir)/OET-extra-ingredients.json \
		--output $(SB_output_dir) --filename OET-LV-SB.zip \
		--revision '$(SB_revision)' --timestamp '$(SB_timestamp)' --schema $(SB_schema) --schema-version $(SB_version)

$(SB_output_dir)/OET-RV-SB.zip: $(SB_inputs) $(SB_code) $(SB_metadata) $(SB_schema_files)
	@$(SB_run) ../exportedFiles/cleanedUSFM/ReadersVersion \
		--metadata $(SB_metadata_dir)/OET-RV.metadata.json \
		--extra-ingredients $(SB_metadata_dir)/OET-extra-ingredients.json \
		--output $(SB_output_dir) --filename OET-RV-SB.zip \
		--revision '$(SB_revision)' --timestamp '$(SB_timestamp)' --schema $(SB_schema) --schema-version $(SB_version)

# Add this dependency to include the ZIPs in the normal full build:
# ALL: scripture-burrito
