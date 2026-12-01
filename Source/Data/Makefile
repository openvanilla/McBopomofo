PYTHON ?= python3

.PHONY: sort clean format typecheck analyze tui

all: data.txt data-plain-bpmf.txt associated-phrases-v2.txt

install: all

data-plain-bpmf.txt: curation/compilers/plain_bpmf_compiler.py \
	curation/compilers/compiler_utils.py \
	BPMFBase.txt BPMFPunctuations.txt
	$(PYTHON) -m curation.compilers.plain_bpmf_compiler \
		--bpmf_base BPMFBase.txt \
		--punctuations BPMFPunctuations.txt \
		--output data-plain-bpmf.txt

data-raw.txt: curation/compilers/main_compiler.py \
	curation/compilers/compiler_utils.py \
	BPMFBase.txt BPMFMappings.txt BPMFPunctuations.txt \
	PhraseFreq.txt phrase.occ Symbols.txt Macros.txt \
	heterophony1.list heterophony2.list heterophony3.list
	$(PYTHON) -m curation.compilers.main_compiler \
		--heterophony1 heterophony1.list \
		--heterophony2 heterophony2.list \
		--heterophony3 heterophony3.list \
		--phrase_freq PhraseFreq.txt \
		--bpmf_mappings BPMFMappings.txt \
		--bpmf_base BPMFBase.txt \
		--punctuations BPMFPunctuations.txt \
		--symbols Symbols.txt \
		--macros Macros.txt \
		--output data-raw.txt

data.txt: curation/compilers/postprocess.py curation/mandarin/grid.py data-raw.txt Postprocess.txt
	$(PYTHON) -m curation.compilers.postprocess \
		--input data-raw.txt \
		--directive Postprocess.txt \
		--output data.txt

associated-phrases-v2.txt: data.txt curation/builders/phrase_deriver.py associated-punctuation.txt
	$(PYTHON) -m curation.builders.phrase_deriver $< $@ associated-punctuation.txt

PhraseFreq.txt: curation/builders/frequency_builder.py phrase.occ exclusion.txt
	$(PYTHON) -m curation.builders.frequency_builder

clean:
	rm -f data.txt data-raw.txt data-plain-bpmf.txt phrase.list Tools/mcb_tui

# FOR INTERNAL USE
_install: tidy sort check all
	@cp -a data.txt data-plain-bpmf.txt $(HOME)/Library/Input\ Methods/McBopomofo.app/Contents/Resources/
	@pkill -HUP -f McBopomofo || echo McBopomofo is not running
_deploy: _install
	@rsync -avx data.txt data-plain-bpmf.txt $(RHOST):"Library/Input\ Methods/McBopomofo.app/Contents/Resources/"
	@test "$(RHOST)" && ssh $(RHOST) "pkill -HUP -f McBopomofo || echo McBopomofo is not running" || true

sort: SHELL:=/bin/bash
sort: export LC_ALL=C
sort:
	@env LC_ALL=C sort -k1 phrase.occ | uniq | grep -v '^$$' > tmp
	@mv tmp phrase.occ
	@env LC_ALL=C sort -k1 BPMFMappings.txt | uniq | grep -v '^$$' > tmp
	@mv tmp BPMFMappings.txt
	@env LC_ALL=C sort -k1 heterophony1.list|uniq>tmp
	@mv tmp heterophony1.list
	@env LC_ALL=C sort -k1 heterophony2.list|uniq>tmp
	@mv tmp heterophony2.list
	@env LC_ALL=C sort -k1 heterophony3.list|uniq>tmp
	@mv tmp heterophony3.list
	@env LC_ALL=C sort -k1 exclusion.txt|uniq>tmp
	@mv tmp exclusion.txt
	@env LC_ALL=C sort -k1 Symbols.txt | uniq | grep -v '^$$' > tmp
	@mv tmp Symbols.txt

check: SHELL:=/bin/bash
check: export LC_ALL=C
check:
	@python3 scripts/check.py

tidy:
	@sed -i '' -e 's/ //g' phrase.occ
	@sed -i '' -e 's/	/ /g;s/  / /g;s/ $$//g' BPMFMappings.txt
	@sed -i '' -e 's/｜/ㄧ/g;s/　/ /g' BPMFMappings.txt
	@sed -i '' -e 's/ [:0-9:]*$$//g' BPMFMappings.txt
	@sed -i '' -e 's/1/˙/g;s/2/ˊ/g;s/3/ˇ/g;s/4/ˋ/g' BPMFMappings.txt

_phrase.occ: phrase.list
	@$(PYTHON) -m curation.builders.occurrence_counter -j 1 phrase.list > tmp && mv tmp phrase.occ

phrase.list: BPMFBase.txt BPMFMappings.txt
	awk '{print $$1}' phrase.occ > phrase.list
_myclean:
	cd ../.. && xcodebuild -derivedDataPath build clean
_myprodbuild:
	cd ../.. && \
        xcodebuild \
          -scheme McBopomofo \
          -configuration Release \
          -derivedDataPath build \
          build
_mydebugbuild:
	cd ../.. && \
        xcodebuild \
          -scheme McBopomofo \
          -configuration Debug \
          -derivedDataPath build \
          build
_mycodecheck:
	@for myfile in curation/*/*.py scripts/*.py; do \
            pycodestyle --ignore=E501,E722,E701,E221,W605 $$myfile; \
        done

format:
	black \
		curation/analyzers/find_cover_issues.py \
		curation/builders/occurrence_counter.py \
		curation/builders/reading_guesser.py \
		curation/mandarin/*.py \
		curation/compilers/postprocess.py \
		curation/utils/lmreader.py \
		curation/utils/reading_index.py \
		tests/*.py

typecheck:
	mypy \
		curation/analyzers/find_cover_issues.py \
		curation/builders/occurrence_counter.py \
		curation/builders/reading_guesser.py \
		curation/compilers/postprocess.py \
		curation/utils/reading_index.py


ANALYZE_LIMIT = 50

analyze: curation/analyzers/find_cover_issues.py data.txt
	$(PYTHON) -m curation.analyzers.find_cover_issues \
		--input data.txt \
		--limit $(ANALYZE_LIMIT)

# --- TUI Simulator ---
CXX ?= c++
CXXFLAGS ?= -std=c++20 -O2 -Wall
ENGINE_DIR := ../Engine

TUI_ENGINE_SRCS := \
	$(ENGINE_DIR)/gramambular2/reading_grid.cpp \
	$(ENGINE_DIR)/Mandarin/Mandarin.cpp \
	$(ENGINE_DIR)/AssociatedPhrasesV2.cpp \
	$(ENGINE_DIR)/ByteBlockBackedDictionary.cpp \
	$(ENGINE_DIR)/McBopomofoLM.cpp \
	$(ENGINE_DIR)/MemoryMappedFile.cpp \
	$(ENGINE_DIR)/ParselessPhraseDB.cpp \
	$(ENGINE_DIR)/ParselessLM.cpp \
	$(ENGINE_DIR)/PhraseReplacementMap.cpp \
	$(ENGINE_DIR)/UTF8Helper.cpp \
	$(ENGINE_DIR)/UserOverrideModel.cpp \
	$(ENGINE_DIR)/UserPhrasesLM.cpp \
	$(ENGINE_DIR)/VariantAnnotator.cpp

Tools/mcb_tui: Tools/mcb_tui.cpp $(TUI_ENGINE_SRCS)
	$(CXX) $(CXXFLAGS) \
		-I$(ENGINE_DIR) -I$(ENGINE_DIR)/gramambular2 -I$(ENGINE_DIR)/Mandarin \
		$^ -o $@

tui: Tools/mcb_tui data.txt
	./Tools/mcb_tui data.txt
