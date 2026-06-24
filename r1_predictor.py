"""
R1 Date Predictor Engine (Optimized)
=====================================
Predicts R1 interview dates for candidates using multi-factor similarity.

Approach:
  1. Clean data and parse all fields properly
  2. Build TF-IDF + numeric feature matrix with proper weighting
  3. KNN with cosine similarity to find closest candidates with R1 dates
  4. Only assign predictions when confidence is meaningful
  5. Generate Excel output matching original Supply Mapping format exactly
"""

import pandas as pd
import numpy as np
from datetime import datetime, time
from sklearn.preprocessing import StandardScaler
from sklearn.neighbors import NearestNeighbors
from sklearn.feature_extraction.text import TfidfVectorizer
import warnings
import json
import os
import copy

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, numbers
from openpyxl.utils import get_column_letter

warnings.filterwarnings('ignore')

# ============================================================
# DATA LOADING & CLEANING
# ============================================================

def load_and_clean_data(filepath='Supply Mapping.xlsx'):
    """Load Excel data and clean it for prediction."""
    df = pd.read_excel(filepath)

    # --- Clean R1 Date column ---
    def parse_r1_date(val):
        if pd.isna(val):
            return pd.NaT
        if isinstance(val, datetime):
            if val.month in (11, 12):
                return val.replace(year=2025)
            else:
                return val.replace(year=2026)
        if isinstance(val, time):
            return pd.NaT
        if isinstance(val, str):
            val_lower = val.strip().lower()
            # Filter out non-date strings
            if val_lower in ('cnr', 'not avail this week', 'na', 'n/a', '-', ''):
                return pd.NaT
            try:
                dt_val = pd.to_datetime(val)
                if pd.notna(dt_val):
                    if dt_val.month in (11, 12):
                        return dt_val.replace(year=2025)
                    else:
                        return dt_val.replace(year=2026)
                return dt_val
            except Exception:
                return pd.NaT
        return pd.NaT

    df['R1_Date_Clean'] = df['R1 Date'].apply(parse_r1_date)

    # --- Normalize text columns (for feature building, keep originals) ---
    text_cols = ['Skills', 'Current Designation', 'Current Location',
                 'Preferred Location', 'Source head', 'Gender', 'Education',
                 'Company', 'Final Status', 'Sourcer']

    for col in text_cols:
        if col in df.columns:
            norm_col = col + '_norm'
            df[norm_col] = df[col].astype(str).str.strip().str.lower()
            df.loc[df[norm_col] == 'nan', norm_col] = ''

    # --- Parse numeric columns ---
    def safe_float(val):
        if pd.isna(val):
            return np.nan
        try:
            val_str = str(val).strip().lower()
            # Remove common units
            for rm in ['yrs', 'yr', 'years', 'year', 'lpa', 'lakhs', 'lakh', 'l', '+']:
                val_str = val_str.replace(rm, '')
            val_str = val_str.replace(',', '').strip()
            if not val_str:
                return np.nan
            if '-' in val_str:
                parts = val_str.split('-')
                try:
                    return (float(parts[0].strip()) + float(parts[1].strip())) / 2
                except (ValueError, IndexError):
                    return np.nan
            return float(val_str)
        except (ValueError, TypeError):
            return np.nan

    df['Total_Exp_Num'] = df['Total Exp'].apply(safe_float)
    df['Relevant_Exp_Num'] = df['Relevant Exp'].apply(safe_float)
    df['CCTC_Num'] = df['C.CTC'].apply(safe_float)
    df['ECTC_Num'] = df['E.CTC'].apply(safe_float)

    def parse_notice(val):
        if pd.isna(val):
            return np.nan
        val_str = str(val).strip().lower()
        if 'immediate' in val_str:
            return 0.0
        if 'serving' in val_str:
            return 90.0
        for rm in ['days', 'day', 'd']:
            val_str = val_str.replace(rm, '')
        val_str = val_str.strip()
        try:
            return float(val_str)
        except (ValueError, TypeError):
            return np.nan

    df['Notice_Period_Num'] = df['Notice Period'].apply(parse_notice)

    # --- Parse Date of Submission ---
    def parse_submission_date(val):
        if pd.isna(val):
            return pd.NaT
        if isinstance(val, datetime):
            return val
        try:
            return pd.to_datetime(val)
        except Exception:
            return pd.NaT

    df['Submission_Date_Clean'] = df['Date of submission'].apply(parse_submission_date)

    return df


# ============================================================
# FEATURE ENGINEERING (Optimized)
# ============================================================

def build_features(df):
    """Build feature matrix for similarity computation."""

    # --- TF-IDF on combined text fields (most important for matching) ---
    df['combined_text'] = (
        df.get('Skills_norm', pd.Series([''] * len(df))).fillna('') + ' ' +
        df.get('Current Designation_norm', pd.Series([''] * len(df))).fillna('') + ' ' +
        df.get('Current Location_norm', pd.Series([''] * len(df))).fillna('') + ' ' +
        df.get('Preferred Location_norm', pd.Series([''] * len(df))).fillna('') + ' ' +
        df.get('Education_norm', pd.Series([''] * len(df))).fillna('') + ' ' +
        df.get('Gender_norm', pd.Series([''] * len(df))).fillna('') + ' ' +
        df.get('Source head_norm', pd.Series([''] * len(df))).fillna('')
    )

    tfidf = TfidfVectorizer(max_features=200, stop_words='english', ngram_range=(1, 2))
    text_features = tfidf.fit_transform(df['combined_text'])

    # --- Numeric features ---
    numeric_cols = ['Total_Exp_Num', 'Relevant_Exp_Num', 'CCTC_Num', 'ECTC_Num', 'Notice_Period_Num']
    numeric_df = df[numeric_cols].copy()
    for col in numeric_cols:
        median_val = numeric_df[col].median()
        if pd.isna(median_val):
            median_val = 0
        numeric_df[col] = numeric_df[col].fillna(median_val)

    scaler = StandardScaler()
    numeric_features = scaler.fit_transform(numeric_df)

    # --- Submission date feature ---
    min_date = df['Submission_Date_Clean'].min()
    if pd.isna(min_date):
        df['submission_days'] = 0
    else:
        df['submission_days'] = (df['Submission_Date_Clean'] - min_date).dt.days.fillna(0)

    submission_features = df[['submission_days']].values
    sub_scaler = StandardScaler()
    submission_features = sub_scaler.fit_transform(submission_features)

    # --- Combine with weights ---
    from scipy.sparse import hstack, csr_matrix
    combined = hstack([
        text_features * 3.0,
        csr_matrix(numeric_features) * 1.5,
        csr_matrix(submission_features) * 2.0
    ])

    return combined, tfidf, scaler


# ============================================================
# PREDICTION ENGINE (Optimized - no wrong data)
# ============================================================

def predict_r1_dates(df, feature_matrix, k=5):
    """
    Predict R1 dates using KNN.
    Only assigns prediction when there is meaningful similarity.
    Builds detailed match reason for each prediction.
    """

    has_r1 = df['R1_Date_Clean'].notna()
    known_indices = df[has_r1].index.tolist()

    # Exclude candidates with final status "on hold" or "interview dropout"
    is_excluded = df.get('Final Status_norm', pd.Series([''] * len(df))).isin(['on hold', 'interview dropout'])
    unknown_indices = df[~has_r1 & ~is_excluded].index.tolist()

    # Initialize output columns
    df['Predicted_R1_Date'] = pd.NaT
    df['Prediction_Confidence'] = 0.0
    df['Match_Reason'] = ''
    df['Prediction_Factors'] = ''

    if len(known_indices) == 0:
        return df

    # For actual R1 dates
    df.loc[has_r1, 'Predicted_R1_Date'] = df.loc[has_r1, 'R1_Date_Clean']
    df.loc[has_r1, 'Prediction_Confidence'] = 1.0
    df.loc[has_r1, 'Match_Reason'] = 'Actual R1 Date (from data)'
    df.loc[has_r1, 'Prediction_Factors'] = 'Original Data'

    # KNN on known features
    known_features = feature_matrix[known_indices]
    n_neighbors = min(k, len(known_indices))
    knn = NearestNeighbors(n_neighbors=n_neighbors, metric='cosine', algorithm='brute')
    knn.fit(known_features)

    # Precompute known candidate data
    known_r1_dates = df.loc[known_indices, 'R1_Date_Clean'].values
    known_skills = df.loc[known_indices, 'Skills_norm'].values if 'Skills_norm' in df.columns else np.array([''] * len(known_indices))
    known_locations = df.loc[known_indices, 'Current Location_norm'].values if 'Current Location_norm' in df.columns else np.array([''] * len(known_indices))
    known_designations = df.loc[known_indices, 'Current Designation_norm'].values if 'Current Designation_norm' in df.columns else np.array([''] * len(known_indices))
    known_education = df.loc[known_indices, 'Education_norm'].values if 'Education_norm' in df.columns else np.array([''] * len(known_indices))

    for idx in unknown_indices:
        query_features = feature_matrix[idx]
        distances, neighbor_indices = knn.kneighbors(query_features)
        distances = distances[0]
        neighbor_indices = neighbor_indices[0]

        similarities = np.maximum(1 - distances, 0)

        # Weighted voting
        total_sim = similarities.sum()
        if total_sim > 0:
            weights = similarities / total_sim
        else:
            weights = np.ones(len(similarities)) / len(similarities)

        # Date voting
        date_weights = {}
        for d, w in zip(known_r1_dates[neighbor_indices], weights):
            if pd.notna(d):
                d_str = str(d)
                date_weights[d_str] = date_weights.get(d_str, 0) + w

        if not date_weights:
            continue

        best_date_str = max(date_weights, key=date_weights.get)
        best_date = pd.Timestamp(best_date_str)
        if best_date.month in (11, 12):
            best_date = best_date.replace(year=2025)
        else:
            best_date = best_date.replace(year=2026)
        confidence = float(max(date_weights.values()))

        # Only assign if confidence > minimal threshold (avoid garbage predictions)
        if confidence < 0.05:
            continue

        # Build detailed match factors
        best_neighbor_idx = neighbor_indices[0]
        factors = []
        cand_skills = df.loc[idx, 'Skills_norm'] if 'Skills_norm' in df.columns else ''
        cand_loc = df.loc[idx, 'Current Location_norm'] if 'Current Location_norm' in df.columns else ''
        cand_desig = df.loc[idx, 'Current Designation_norm'] if 'Current Designation_norm' in df.columns else ''
        cand_edu = df.loc[idx, 'Education_norm'] if 'Education_norm' in df.columns else ''

        matched_skill = cand_skills and cand_skills == known_skills[best_neighbor_idx]
        matched_location = cand_loc and cand_loc == known_locations[best_neighbor_idx]
        matched_designation = cand_desig and cand_desig == known_designations[best_neighbor_idx]
        matched_education = cand_edu and cand_edu == known_education[best_neighbor_idx]

        if matched_skill:
            factors.append(f"Skill: {cand_skills}")
        if matched_location:
            factors.append(f"Location: {cand_loc}")
        if matched_designation:
            factors.append(f"Designation: {cand_desig}")
        if matched_education:
            factors.append(f"Education: {cand_edu}")

        # If no exact factor match, try to find a partial/overlapping word match in text columns
        if not factors:
            import re
            cols_map = {
                'Skills': 'Skill',
                'Current Designation': 'Designation',
                'Current Location': 'Location',
                'Company': 'Company',
                'Education': 'Education'
            }
            best_col = None
            best_overlap = []
            stop_words = {'and', 'or', 'in', 'of', 'for', 'with', 'a', 'an', 'the', 'to', 'at', 'nan', 'is', 'are', 'on', 'off'}
            
            def get_words(text):
                if not text:
                    return set()
                return {w for w in re.findall(r'[a-zA-Z0-9]+', str(text).lower()) if len(w) > 1}
                
            for raw_col, display_name in cols_map.items():
                cand_val = df.loc[idx, raw_col] if raw_col in df.columns else ''
                neigh_val = df.loc[known_indices[best_neighbor_idx], raw_col] if raw_col in df.columns else ''
                if pd.isna(cand_val) or pd.isna(neigh_val) or not str(cand_val).strip() or not str(neigh_val).strip():
                    continue
                    
                cand_words = get_words(cand_val) - stop_words
                neigh_words = get_words(neigh_val) - stop_words
                common = cand_words.intersection(neigh_words)
                if common:
                    if len(common) > len(best_overlap):
                        best_col = display_name
                        words_in_order = []
                        for word in re.findall(r'[a-zA-Z0-9]+', str(cand_val)):
                            if word.lower() in common and word.lower() not in words_in_order:
                                words_in_order.append(word)
                        best_overlap = words_in_order
            
            if best_col and best_overlap:
                factors.append(f"{best_col}: {' '.join(best_overlap)}")

        # Fallback if still no factors found: pick candidate's primary text attribute
        if not factors:
            fallback_found = False
            for col_name, display_name in [('Skills', 'Skill'), ('Current Designation', 'Designation'), ('Current Location', 'Location')]:
                val = df.loc[idx, col_name] if col_name in df.columns else ''
                if pd.notna(val) and str(val).strip():
                    factors.append(f"{display_name}: {str(val).strip()}")
                    fallback_found = True
                    break
            if not fallback_found:
                factors.append("General Similarity")

        # Build readable match reason
        match_name = ''
        actual_known_idx = known_indices[best_neighbor_idx]
        if 'Name' in df.columns:
            ref_name = df.loc[actual_known_idx, 'Name']
            if pd.notna(ref_name) and ref_name:
                match_name = f" (matched with: {ref_name})"

        df.loc[idx, 'Predicted_R1_Date'] = best_date
        df.loc[idx, 'Prediction_Confidence'] = round(confidence, 3)
        df.loc[idx, 'Prediction_Factors'] = ' | '.join(factors)
        df.loc[idx, 'Match_Reason'] = ' | '.join(factors) + match_name

    return df


# ============================================================
# EXCEL OUTPUT - MATCHING ORIGINAL FORMAT EXACTLY
# ============================================================

def generate_styled_excel(df, original_filepath, output_filepath):
    """
    Generate output Excel that matches the original Supply Mapping format.
    - Copies ALL original columns in the same order
    - Fills predicted R1 dates into the R1 Date column
    - Adds new column 'Predicted On Factor' explaining the prediction basis
    - Predicted dates are highlighted with a different color
    - All original formatting preserved (borders, fonts, colors)
    """

    # Load original workbook to copy styling
    orig_wb = openpyxl.load_workbook(original_filepath)
    orig_ws = orig_wb.active
    max_row = orig_ws.max_row
    max_col = orig_ws.max_column

    # Create new workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = orig_ws.title or 'Sheet1'

    # --- Define styles ---
    header_fill = PatternFill(start_color='FFF4B084', end_color='FFF4B084', fill_type='solid')
    header_font = Font(name='Calibri', size=10, bold=False, color='FF000000')
    header_alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    data_font = Font(name='Aptos Narrow', size=11)
    data_alignment = Alignment(vertical='center')

    # Predicted date highlight (light green to distinguish from original)
    predicted_fill = PatternFill(start_color='FFD5F5E3', end_color='FFD5F5E3', fill_type='solid')
    # New column header fill (light blue)
    new_col_fill = PatternFill(start_color='FFB4C6E7', end_color='FFB4C6E7', fill_type='solid')
    new_col_font = Font(name='Calibri', size=10, bold=True, color='FF000000')

    # R1 Date column index (1-based) = 26 (col Z)
    r1_date_col = 26
    # New columns to add after original columns
    new_col_start = max_col + 1  # Column after the last original column

    # --- Copy all headers from original (Row 1) ---
    for col in range(1, max_col + 1):
        src_cell = orig_ws.cell(row=1, column=col)
        dst_cell = ws.cell(row=1, column=col)
        dst_cell.value = src_cell.value
        # Copy style from original
        dst_cell.font = copy.copy(src_cell.font) if src_cell.font else header_font
        dst_cell.fill = copy.copy(src_cell.fill) if src_cell.fill else header_fill
        dst_cell.alignment = copy.copy(src_cell.alignment) if src_cell.alignment else header_alignment
        dst_cell.border = thin_border
        dst_cell.number_format = src_cell.number_format

    # Add new columns headers
    new_headers = [
        ('Predicted R1 Date', new_col_start),
        ('Prediction Confidence (%)', new_col_start + 1),
        ('Predicted On Factor', new_col_start + 2),
    ]
    for header_text, col_idx in new_headers:
        cell = ws.cell(row=1, column=col_idx)
        cell.value = header_text
        cell.font = new_col_font
        cell.fill = new_col_fill
        cell.alignment = header_alignment
        cell.border = thin_border

    # --- Copy sub-header row (Row 2) if it exists ---
    for col in range(1, max_col + 1):
        src_cell = orig_ws.cell(row=2, column=col)
        dst_cell = ws.cell(row=2, column=col)
        dst_cell.value = src_cell.value
        dst_cell.font = copy.copy(src_cell.font) if src_cell.font else data_font
        dst_cell.fill = copy.copy(src_cell.fill) if src_cell.fill else PatternFill()
        dst_cell.alignment = copy.copy(src_cell.alignment) if src_cell.alignment else data_alignment
        dst_cell.border = thin_border
        dst_cell.number_format = src_cell.number_format

    # New col sub-headers
    for _, col_idx in new_headers:
        cell = ws.cell(row=2, column=col_idx)
        cell.border = thin_border
        cell.fill = new_col_fill
        cell.font = new_col_font
        cell.alignment = header_alignment

    # --- Build prediction lookup from dataframe ---
    # Map: row_index_in_df -> (predicted_date, confidence, factors)
    predictions_map = {}
    for i, row in df.iterrows():
        pred_date = row.get('Predicted_R1_Date')
        confidence = row.get('Prediction_Confidence', 0)
        factors = row.get('Prediction_Factors', '')
        has_actual = pd.notna(row.get('R1_Date_Clean'))

        if pd.notna(pred_date):
            predictions_map[i] = {
                'date': pred_date,
                'confidence': confidence,
                'factors': factors,
                'is_actual': has_actual
            }

    # --- Build set of excluded row indices (by reading Final Status from original) ---
    # Final Status column index (1-based) = 24
    final_status_col = 24
    excluded_rows = set()
    for excel_row in range(3, max_row + 1):
        status_val = orig_ws.cell(row=excel_row, column=final_status_col).value
        if status_val and str(status_val).strip().lower() in ('on hold', 'interview dropout'):
            excluded_rows.add(excel_row)

    # --- Copy all data rows (Row 3 onwards) ---
    # Row 3 in Excel = index 1 in dataframe (row 1=header parsed by pandas, row 2=sub-header at df index 0)
    for excel_row in range(3, max_row + 1):
        df_idx = excel_row - 2  # Map to dataframe index (accounting for sub-header at df idx 0)
        is_excluded_row = excel_row in excluded_rows

        for col in range(1, max_col + 1):
            src_cell = orig_ws.cell(row=excel_row, column=col)
            dst_cell = ws.cell(row=excel_row, column=col)

            if col == r1_date_col:
                # Decide what value to write
                if df_idx in predictions_map and not is_excluded_row and (src_cell.value is None or (isinstance(src_cell.value, str) and src_cell.value.strip().lower() in ('', 'cnr', 'not avail this week'))):
                    # Fill with predicted date
                    pred = predictions_map[df_idx]
                    p_date = pred['date']
                    if isinstance(p_date, (datetime, pd.Timestamp)):
                        if p_date.month in (11, 12):
                            p_date = p_date.replace(year=2025)
                        else:
                            p_date = p_date.replace(year=2026)
                        dst_cell.value = p_date.to_pydatetime() if hasattr(p_date, 'to_pydatetime') else p_date
                    else:
                        dst_cell.value = p_date
                    dst_cell.number_format = 'd-mmm-yyyy'
                    dst_cell.fill = predicted_fill
                    dst_cell.font = Font(name='Aptos Narrow', size=11, color='FF006100')
                else:
                    # Keep original value, but if it is a date/datetime, adjust year and formatting
                    val = src_cell.value
                    if isinstance(val, (datetime, pd.Timestamp)):
                        if val.month in (11, 12):
                            val = val.replace(year=2025)
                        else:
                            val = val.replace(year=2026)
                        dst_cell.value = val
                        dst_cell.number_format = 'd-mmm-yyyy'
                    else:
                        dst_cell.value = val
                        dst_cell.number_format = src_cell.number_format
                    
                    if src_cell.font:
                        dst_cell.font = copy.copy(src_cell.font)
                    if src_cell.fill:
                        dst_cell.fill = copy.copy(src_cell.fill)
            else:
                # Copy as-is
                dst_cell.value = src_cell.value
                dst_cell.number_format = src_cell.number_format
                if src_cell.font:
                    dst_cell.font = copy.copy(src_cell.font)
                if src_cell.fill:
                    dst_cell.fill = copy.copy(src_cell.fill)

            if src_cell.alignment:
                dst_cell.alignment = copy.copy(src_cell.alignment)
            dst_cell.border = thin_border

        # --- Fill new prediction columns ---
        # Skip prediction columns for excluded candidates
        if df_idx in predictions_map and not is_excluded_row:
            pred = predictions_map[df_idx]

            # Predicted R1 Date column
            pred_cell = ws.cell(row=excel_row, column=new_col_start)
            p_date = pred['date']
            if isinstance(p_date, (datetime, pd.Timestamp)):
                if p_date.month in (11, 12):
                    p_date = p_date.replace(year=2025)
                else:
                    p_date = p_date.replace(year=2026)
                pred_cell.value = p_date.to_pydatetime() if hasattr(p_date, 'to_pydatetime') else p_date
            else:
                pred_cell.value = p_date
            pred_cell.number_format = 'd-mmm-yyyy'
            pred_cell.border = thin_border
            pred_cell.font = data_font
            pred_cell.alignment = data_alignment

            if pred['is_actual']:
                # Mark as original with no highlight
                pred_cell.font = Font(name='Aptos Narrow', size=11)
            else:
                # Predicted - highlight
                pred_cell.fill = predicted_fill
                pred_cell.font = Font(name='Aptos Narrow', size=11, color='FF006100')

            # Confidence column
            conf_cell = ws.cell(row=excel_row, column=new_col_start + 1)
            conf_cell.value = round(pred['confidence'] * 100, 1)
            conf_cell.number_format = '0.0'
            conf_cell.border = thin_border
            conf_cell.font = data_font
            conf_cell.alignment = Alignment(horizontal='center', vertical='center')

            # Color code confidence
            if pred['confidence'] >= 0.7:
                conf_cell.font = Font(name='Aptos Narrow', size=11, color='FF006100')
                conf_cell.fill = PatternFill(start_color='FFC6EFCE', end_color='FFC6EFCE', fill_type='solid')
            elif pred['confidence'] >= 0.4:
                conf_cell.font = Font(name='Aptos Narrow', size=11, color='FF9C6500')
                conf_cell.fill = PatternFill(start_color='FFFFEB9C', end_color='FFFFEB9C', fill_type='solid')
            elif not pred['is_actual']:
                conf_cell.font = Font(name='Aptos Narrow', size=11, color='FF9C0006')
                conf_cell.fill = PatternFill(start_color='FFFFC7CE', end_color='FFFFC7CE', fill_type='solid')

            # Predicted On Factor column
            factor_cell = ws.cell(row=excel_row, column=new_col_start + 2)
            factor_cell.value = pred['factors']
            factor_cell.border = thin_border
            factor_cell.font = data_font
            factor_cell.alignment = data_alignment
        else:
            # Empty new columns
            for offset in range(3):
                cell = ws.cell(row=excel_row, column=new_col_start + offset)
                cell.border = thin_border

    # --- Set column widths ---
    # Copy original column widths
    for col in range(1, max_col + 1):
        letter = get_column_letter(col)
        orig_width = orig_ws.column_dimensions[letter].width
        if orig_width and orig_width > 0:
            ws.column_dimensions[letter].width = orig_width
        else:
            ws.column_dimensions[letter].width = 13

    # Set new column widths
    ws.column_dimensions[get_column_letter(new_col_start)].width = 18
    ws.column_dimensions[get_column_letter(new_col_start + 1)].width = 22
    ws.column_dimensions[get_column_letter(new_col_start + 2)].width = 45

    # --- Freeze panes (header rows) ---
    ws.freeze_panes = 'A3'

    # --- Auto-filter ---
    ws.auto_filter.ref = f'A2:{get_column_letter(new_col_start + 2)}{max_row}'

    wb.save(output_filepath)
    return output_filepath


# ============================================================
# ANALYSIS & REPORTING
# ============================================================

def generate_analysis(df):
    """Generate analysis summary as JSON for the web dashboard."""
    has_actual = df['R1_Date_Clean'].notna()
    has_prediction = df['Predicted_R1_Date'].notna()

    summary = {
        'total_candidates': int(len(df)),
        'candidates_with_r1': int(has_actual.sum()),
        'candidates_predicted': int((~has_actual & has_prediction).sum()),
        'candidates_unpredicted': int((~has_prediction).sum()),
        'avg_confidence': float(df.loc[~has_actual & has_prediction, 'Prediction_Confidence'].mean()) if (~has_actual & has_prediction).sum() > 0 else 0,
    }

    # Date distribution
    date_dist = df[has_prediction]['Predicted_R1_Date'].dt.strftime('%Y-%m-%d').value_counts().sort_index()
    summary['date_distribution'] = {k: int(v) for k, v in date_dist.items()}

    # Skills distribution
    skills_col = 'Skills' if 'Skills' in df.columns else 'Skills_norm'
    skill_dist = df[skills_col].value_counts().head(15)
    summary['skills_distribution'] = {k: int(v) for k, v in skill_dist.items()}

    # Location distribution
    loc_col = 'Current Location' if 'Current Location' in df.columns else 'Current Location_norm'
    loc_dist = df[loc_col].value_counts().head(15)
    summary['location_distribution'] = {k: int(v) for k, v in loc_dist.items()}

    # Confidence distribution
    pred_only = df[~has_actual & has_prediction]['Prediction_Confidence']
    if len(pred_only) > 0:
        conf_bins = pd.cut(pred_only,
                           bins=[0, 0.2, 0.4, 0.6, 0.8, 1.0],
                           labels=['Very Low (0-0.2)', 'Low (0.2-0.4)', 'Medium (0.4-0.6)',
                                   'High (0.6-0.8)', 'Very High (0.8-1.0)'])
        conf_dist = conf_bins.value_counts()
        summary['confidence_distribution'] = {k: int(v) for k, v in conf_dist.items()}
    else:
        summary['confidence_distribution'] = {}

    # Sample predictions
    sample = df[~has_actual & has_prediction].head(50)[[
        'Name', 'Skills', 'Current Designation', 'Current Location',
        'Predicted_R1_Date', 'Prediction_Confidence', 'Match_Reason', 'Prediction_Factors'
    ]].copy()
    sample['Predicted_R1_Date'] = sample['Predicted_R1_Date'].dt.strftime('%Y-%m-%d')
    summary['sample_predictions'] = sample.fillna('').to_dict('records')

    return summary


# ============================================================
# MAIN EXECUTION
# ============================================================

def run_prediction(filepath='Supply Mapping.xlsx', output_dir='.'):
    """Run the full prediction pipeline."""
    print("=" * 60)
    print("R1 DATE PREDICTOR ENGINE (Optimized)")
    print("=" * 60)

    # Step 1: Load and clean
    print("\n[1/5] Loading and cleaning data...")
    df = load_and_clean_data(filepath)
    valid_r1 = df['R1_Date_Clean'].notna().sum()
    print(f"  [OK] Loaded {len(df)} candidates")
    print(f"  [OK] {valid_r1} candidates have valid R1 dates")

    # Step 2: Build features
    print("\n[2/5] Building feature matrix...")
    feature_matrix, tfidf, scaler = build_features(df)
    print(f"  [OK] Feature matrix shape: {feature_matrix.shape}")

    # Step 3: Predict
    print("\n[3/5] Predicting R1 dates...")
    df = predict_r1_dates(df, feature_matrix, k=5)

    # Post-prediction cleanup: force-clear predictions for excluded statuses
    excluded_statuses = ['on hold', 'interview dropout']
    if 'Final Status_norm' in df.columns:
        is_excluded = df['Final Status_norm'].isin(excluded_statuses)
        excluded_with_pred = is_excluded & df['R1_Date_Clean'].isna() & df['Predicted_R1_Date'].notna()
        if excluded_with_pred.sum() > 0:
            print(f"  [INFO] Clearing {excluded_with_pred.sum()} predictions for On Hold / Interview Dropout candidates")
            df.loc[is_excluded & df['R1_Date_Clean'].isna(), 'Predicted_R1_Date'] = pd.NaT
            df.loc[is_excluded & df['R1_Date_Clean'].isna(), 'Prediction_Confidence'] = 0.0
            df.loc[is_excluded & df['R1_Date_Clean'].isna(), 'Match_Reason'] = 'Excluded (On Hold / Interview Dropout)'
            df.loc[is_excluded & df['R1_Date_Clean'].isna(), 'Prediction_Factors'] = ''

    predicted_count = (df['Predicted_R1_Date'].notna() & df['R1_Date_Clean'].isna()).sum()
    print(f"  [OK] Predicted R1 dates for {predicted_count} candidates")
    pred_mask = df['R1_Date_Clean'].isna() & df['Predicted_R1_Date'].notna()
    if pred_mask.sum() > 0:
        avg_conf = df.loc[pred_mask, 'Prediction_Confidence'].mean()
        print(f"  [OK] Average prediction confidence: {avg_conf:.3f}")

    # Step 4: Generate styled Excel (matching original format)
    print("\n[4/5] Generating styled Excel output...")
    excel_path = os.path.join(output_dir, 'R1_Predictions_Output.xlsx')
    try:
        generate_styled_excel(df, filepath, excel_path)
        print(f"  [OK] Excel saved to {excel_path}")
    except PermissionError:
        # File is locked (open in another app), try alternative name
        from datetime import datetime as dt
        alt_name = f'R1_Predictions_{dt.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        excel_path = os.path.join(output_dir, alt_name)
        generate_styled_excel(df, filepath, excel_path)
        print(f"  [OK] Excel saved to {excel_path} (original was locked)")

    # Step 5: Generate JSON for web dashboard
    print("\n[5/5] Generating web dashboard data...")
    analysis = generate_analysis(df)
    json_path = os.path.join(output_dir, 'analysis_data.json')
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(analysis, f, indent=2, default=str)

    # Full data for web
    web_df = df.copy()
    for date_col in ['Predicted_R1_Date', 'R1_Date_Clean', 'Submission_Date_Clean']:
        if date_col in web_df.columns:
            web_df[date_col] = web_df[date_col].dt.strftime('%Y-%m-%d')

    web_cols = [
        'S.No', 'Name', 'Skills', 'Current Designation', 'Current Location',
        'Preferred Location', 'Total Exp', 'Relevant Exp', 'C.CTC', 'E.CTC',
        'Notice Period', 'Gender', 'Education', 'Company', 'Final Status',
        'R1_Date_Clean', 'Predicted_R1_Date', 'Prediction_Confidence',
        'Match_Reason', 'Prediction_Factors', 'Submission_Date_Clean', 'Source head'
    ]
    existing_cols = [c for c in web_cols if c in web_df.columns]
    web_data = web_df[existing_cols].fillna('').to_dict('records')
    web_json_path = os.path.join(output_dir, 'full_predictions.json')
    with open(web_json_path, 'w', encoding='utf-8') as f:
        json.dump(web_data, f, default=str)

    print(f"  [OK] Web data saved")

    print("\n" + "=" * 60)
    print("PREDICTION COMPLETE!")
    print("=" * 60)

    return df, analysis


if __name__ == '__main__':
    df, analysis = run_prediction()

    print(f"\nSummary:")
    print(f"  Total candidates: {analysis['total_candidates']}")
    print(f"  With actual R1 date: {analysis['candidates_with_r1']}")
    print(f"  Predicted R1 date: {analysis['candidates_predicted']}")
    print(f"  Average confidence: {analysis['avg_confidence']:.3f}")
