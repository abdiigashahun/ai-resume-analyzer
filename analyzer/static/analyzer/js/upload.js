(function () {
    const scriptEl = document.currentScript;
    const maxMb = Number(scriptEl?.dataset.maxMb || 5);
    const maxBytes = maxMb * 1024 * 1024;

    const dropZone = document.getElementById("drop-zone");
    const fileInput = document.getElementById("resume-input");
    const emptyState = document.getElementById("drop-zone-empty");
    const selectedState = document.getElementById("drop-zone-selected");
    const selectedName = document.getElementById("selected-file-name");
    const selectedSize = document.getElementById("selected-file-size");
    const clearBtn = document.getElementById("clear-file-btn");

    const clientErrorBanner = document.getElementById("client-error-banner");
    const clientErrorText = document.getElementById("client-error-text");

    const analyzeForm = document.getElementById("analyze-form");
    const demoForm = document.getElementById("demo-form");
    const submitBtn = document.getElementById("submit-btn");
    const demoBtn = document.getElementById("demo-btn");

    const jdTextarea = document.getElementById("job-description");
    const jdCounter = document.getElementById("jd-counter");

    const loadingOverlay = document.getElementById("loading-overlay");
    const loadingStatus = document.getElementById("loading-status");

    function showClientError(message) {
        if (!clientErrorBanner || !clientErrorText) return;
        clientErrorText.textContent = message;
        clientErrorBanner.classList.remove("hidden");
    }

    function hideClientError() {
        if (!clientErrorBanner) return;
        clientErrorBanner.classList.add("hidden");
    }

    function formatBytes(bytes) {
        if (bytes < 1024) return `${bytes} B`;
        if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
        return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    }

    function clearSelectedFile() {
        if (fileInput) fileInput.value = "";
        emptyState?.classList.remove("hidden");
        selectedState?.classList.add("hidden");
        selectedState?.classList.remove("flex");
    }

    function validateAndPreviewFile(file) {
        hideClientError();
        if (!file) {
            clearSelectedFile();
            return false;
        }

        const isPdfType = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
        if (!isPdfType) {
            clearSelectedFile();
            showClientError("Only PDF files are supported. Please select a .pdf resume.");
            return false;
        }

        if (file.size === 0) {
            clearSelectedFile();
            showClientError("The selected file is empty. Please choose a valid PDF resume.");
            return false;
        }

        if (file.size > maxBytes) {
            clearSelectedFile();
            showClientError(`File exceeds the ${maxMb} MB limit (${formatBytes(file.size)}). Please upload a smaller PDF.`);
            return false;
        }

        if (selectedName) selectedName.textContent = file.name;
        if (selectedSize) selectedSize.textContent = formatBytes(file.size);
        emptyState?.classList.add("hidden");
        selectedState?.classList.remove("hidden");
        selectedState?.classList.add("flex");
        return true;
    }

    function startLoadingState() {
        if (!loadingOverlay) return;
        loadingOverlay.classList.remove("hidden");
        if (submitBtn) submitBtn.disabled = true;
        if (demoBtn) demoBtn.disabled = true;

        const stages = [
            "Validating PDF and extracting text...",
            "Evaluating resume structure and ATS compatibility...",
            "Generating keyword gaps and rewritten bullet suggestions...",
        ];
        let step = 0;
        setInterval(() => {
            step = (step + 1) % stages.length;
            if (loadingStatus) {
                loadingStatus.textContent = stages[step];
            }
        }, 2800);
    }

    if (dropZone && fileInput) {
        dropZone.addEventListener("click", (event) => {
            if (event.target === clearBtn || clearBtn?.contains(event.target)) {
                return;
            }
            fileInput.click();
        });

        dropZone.addEventListener("keydown", (event) => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                fileInput.click();
            }
        });

        ["dragenter", "dragover"].forEach((evt) => {
            dropZone.addEventListener(evt, (event) => {
                event.preventDefault();
                dropZone.classList.add("border-indigo-500", "bg-indigo-50/50");
            });
        });

        ["dragleave", "drop"].forEach((evt) => {
            dropZone.addEventListener(evt, (event) => {
                event.preventDefault();
                dropZone.classList.remove("border-indigo-500", "bg-indigo-50/50");
            });
        });

        dropZone.addEventListener("drop", (event) => {
            const files = event.dataTransfer?.files;
            if (!files || files.length === 0) return;

            const file = files[0];
            if (validateAndPreviewFile(file)) {
                const transfer = new DataTransfer();
                transfer.items.add(file);
                fileInput.files = transfer.files;
            }
        });

        fileInput.addEventListener("change", () => {
            const file = fileInput.files?.[0];
            validateAndPreviewFile(file);
        });
    }

    clearBtn?.addEventListener("click", (event) => {
        event.stopPropagation();
        hideClientError();
        clearSelectedFile();
    });

    if (jdTextarea && jdCounter) {
        const updateCounter = () => {
            jdCounter.textContent = `${jdTextarea.value.length.toLocaleString()} / 10,000`;
        };
        updateCounter();
        jdTextarea.addEventListener("input", updateCounter);
    }

    analyzeForm?.addEventListener("submit", (event) => {
        const file = fileInput?.files?.[0];
        if (!validateAndPreviewFile(file)) {
            event.preventDefault();
            if (!file) {
                showClientError("Please select or drop a PDF resume before clicking Analyze.");
            }
            return;
        }
        startLoadingState();
    });

    demoForm?.addEventListener("submit", () => {
        hideClientError();
        startLoadingState();
    });

    // Reset loading overlay if user navigates back via browser bfcache.
    window.addEventListener("pageshow", (event) => {
        if (event.persisted && loadingOverlay) {
            loadingOverlay.classList.add("hidden");
        }
    });
})();
