# CatalogSync AI — Automated E-Commerce Catalog & Inventory Updater

* **Live Web Application (React + FastAPI):** https://auto-catalog-fixer.vercel.app/
* **Full-Stack Source Code (GitHub):** https://github.com/Shahid-Ali-Dev/Auto-Catalog-Fixer
* **Walkthrough Video:** <https://drive.google.com/file/d/1rWZytOcX4mEcABxxL_zVPdtl1771waa8/view?usp=sharing>

An automated solution that reconciles daily supplier harvest sheets (`Farmer Extract`) with an existing e-commerce catalog (`Product Details`), updating **Sale Price**, **MRP**, and **Stock Quantity** while preserving all other catalog fields and spreadsheet formatting.

The core Python engine runs in two modes using the exact same pipeline:
1. **Command-Line Mode (`cli.py`):** One-command local batch processing for automated workflows.
2. **Web App Mode (`FastAPI` + `React`):** A browser interface to upload spreadsheets, inspect match decisions, manually resolve ambiguous items via a dropdown, and download updated Excel files.

---

## 1. Approach & How It Works

### Step 1: Safe Workbook Loading & Normalization
- **Format Handling:** Automatically detects whether an `.xls` or `.xlsx` file is an OpenXML workbook or a legacy binary `.xls` file and normalizes it without losing hidden row states.
- **Preserving Hidden Rows:** The provided `Product Details` sheet contains a saved Excel AutoFilter (25 visible rows and 789 hidden rows across 818 total rows). Instead of rewriting the file with `pandas` (which strips filters, styles, and hidden rows), the pipeline reads all rows for matching and uses `openpyxl` to edit **only** the `price`, `mrp_price`, and `stock` cells in place on matched rows.
- **Multilingual & Unit Normalization:**
  - Converts Hindi pack labels into standard weights and counts (e.g., `ढाई सौ ग्राम` -> `250 g`, `आधा किलो` -> `500 g`, `एक किलो` -> `1000 g`, `एक` -> `1 piece`).
  - Parses weight ranges such as `450-550 gm` or `950 - 1050 gm` with a tolerance window so `1 kg` Papaya matches `950 - 1050 gm`.
  - Cleans product names by removing noise words (`- Natural`, `(For Curry)`) and splitting `/` aliases (`Palak / Spinach` -> `palak`, `spinach`).
- **Pack-to-Stock Reconciliation:** Catalog `stock` tracks individual sellable packs rather than bulk weight. When a supplier delivers `2 kg` of Yellow Capsicum packed in `0.25 kg` units (`Count of Pack = 8`), the pipeline adds `8` packs to the `250 gm` SKU (`0x4r`) rather than adding `2`.

### Step 2: Two-Tier Hybrid Product Matching
1. **Fast Deterministic & Fuzzy Match (`RapidFuzz`):** Filters catalog candidates by pack-size compatibility and scores name/alias similarity. Clear high-confidence matches (>= 92% similarity with a clear margin over the runner-up) resolve instantly without an API call.
2. **AI Semantic Judge (`Groq API` — `openai/gpt-oss-120b`):** Invoked only when a row has low confidence, regional synonyms, or conflicting pack variants. Using strict JSON schema output, the model decides between `AUTO_MATCH`, `AMBIGUOUS`, and `UNMATCHED` with human-readable reasoning.
3. **Offline Fallback:** If no `GROQ_API_KEY` is configured or the network is unavailable, the pipeline falls back to deterministic thresholds and routes uncertain items to `AMBIGUOUS` rather than failing.

### Step 3: Reporting & Verification
Every run outputs:
- **`Updated_Product_Details.xlsx`:** The original catalog with updated `price`, `mrp_price`, and `stock` on auto-matched SKUs.
- **`Sync_Audit_Report.xlsx`:** A 3-tab workbook separating **Updated Products**, **Ambiguous Manual Review**, and **Unmatched / New Products**.
- **`Dev_Detailed_Audit_Report.xlsx`:** A 5-tab cell-by-cell diff check confirming zero unintended edits across all 818 rows.

---

## 2. Results on the Provided Dataset

| Farmer Product | Pack & Qty | Status | Matched Catalog SKU | Price / MRP | Stock Change |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Palak** | 1 Bundle (45) | `AUTO_MATCH` | `Palak / Spinach - Natural` (`ID: 5`) | `29` / `30` | `990 -> 1035` (`+45`) |
| **Yellow Capsicum** | 0.25 kg (2 kg / 8 packs) | `AUTO_MATCH` | `Yellow Capsicum - Natural` — `ढाई सौ ग्राम` (`ID: 0x4r`) | `55` / `55` | `0 -> 8` (`+8`) |
| **Raw Banana** | 1 Piece (4) | `AUTO_MATCH` | `Raw Banana (For Curry) - Natural` — `एक` (`ID: 15`) | `21` / `25` | `1 -> 5` (`+4`) |
| **Papaya** | 1 kg (5) | `AUTO_MATCH` | `Papaya` — `950 - 1050 gm` (`ID: 111`) | `55` / `55` | `3 -> 8` (`+5`) |
| **Rose Apple** | 0.25 kg (2 kg / 8 packs) | `AMBIGUOUS` | Matches `Rose Apple/Panneer` (`ID: 22` `500g`, `ID: 23` `1kg`), pack conflict | Held | Held for review |
| **Cauliflower, 1 pc** | 1 Piece (4) | `UNMATCHED` | Not present in catalog | — | Reported in Tab 3 |
| **Lettuce Green** | 1 Bundle (2) | `UNMATCHED` | Not present in catalog | — | Reported in Tab 3 |
| **Mint Leaves** | 1 Bundle (2) | `UNMATCHED` | Not present in catalog | — | Reported in Tab 3 |
| **Beetroot Ooty** | 0.5 kg (1.5 kg / 3 packs) | `UNMATCHED` | Not present in catalog | — | Reported in Tab 3 |

---

## 3. Tools & Technologies Used
- **Backend & Data Engine:** Python 3.11+, `pandas`, `openpyxl`, `xlrd`, `rapidfuzz`, `pydantic`
- **AI Entity Resolution:** Groq API (`openai/gpt-oss-120b` with Structured Outputs)
- **API & Web Interface:** FastAPI, Uvicorn, React 18, TypeScript, Vite, Tailwind CSS

---

## 4. Execution Steps

### Option A: Run via Command Line (Local Files)
1. Navigate to `backend/` and install dependencies:
   ```bash
   cd backend
   python -m venv venv
   source venv/bin/activate        # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. *(Optional)* Configure your Groq API key for Tier-2 semantic matching (runs offline via RapidFuzz fallback if skipped):
   ```bash
   cp .env.example .env
   # Add GROQ_API_KEY=your_key_here inside .env
   ```
3. Run the sync script:
   ```bash
   python cli.py --farmer "Farmer Extract.xls" --catalog "Product Details.xls"
   ```
   Outputs are saved to:
   - `backend/output/Updated_Product_Details.xlsx`
   - `backend/output/Sync_Audit_Report.xlsx`
   - `backend/output/Dev_Detailed_Audit_Report.xlsx`

### Option B: Run the Web UI (FastAPI + React)
1. Start the FastAPI backend server from `backend/`:
   ```bash
   cd backend
   uvicorn api:app --reload --port 8000
   ```
2. In a second terminal, install frontend packages and start the React dev server:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
3. Open `http://localhost:5173` in your browser:
   - Upload `Farmer Extract.xls` and `Product Details.xls`.
   - Click **Run Catalog Sync** to view auto-matched, ambiguous, and unmatched rows.
   - Use the dropdown on flagged rows in **Manual Review** to map or confirm new items, click **Apply Manual Resolutions**, and download **Updated Product Excel** and **3-Tab Audit Report**.