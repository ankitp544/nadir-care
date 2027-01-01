from typing import Dict, Any, List
from enum import Enum

class RecommendationType(str, Enum):
    ADMISSION = "ADMISSION"
    DOCTOR_VISIT = "DOCTOR_VISIT"
    HOME_MEDICATION = "HOME_MEDICATION"
    ROUTINE_FOLLOW_UP = "ROUTINE_FOLLOW_UP"


def _vision_anc_recommendation(anc: Dict[str, Any]) -> Dict[str, Any]:
    """Provide provisional ANC guidance without inferring treatment or admission."""
    value = anc["anc_value"]
    if value < 500:
        recommendation, severity = RecommendationType.DOCTOR_VISIT, "critical"
        reasoning = "The calculated or extracted ANC is severely low. Seek urgent medical assessment."
        actions = ["Contact a healthcare professional urgently.",
                   "If you have a fever of 38°C (100.4°F) or feel seriously unwell, seek emergency care immediately."]
    elif value < 1000:
        recommendation, severity = RecommendationType.DOCTOR_VISIT, "high"
        reasoning = "The ANC is moderately low. Prompt medical review is recommended."
        actions = ["Contact your clinician promptly to review the result.",
                   "Seek urgent care if you develop a fever or feel seriously unwell."]
    elif value < 1500:
        recommendation, severity = RecommendationType.DOCTOR_VISIT, "moderate"
        reasoning = "The ANC is mildly low by a commonly used adult threshold."
        actions = ["Arrange a clinician review of the report and any symptoms."]
    elif value > 8000:
        recommendation, severity = RecommendationType.DOCTOR_VISIT, "moderate"
        reasoning = "The ANC may be above the adult reference range. Check the laboratory's range with your clinician."
        actions = ["Arrange a clinician review of the report in the context of your symptoms."]
    else:
        recommendation, severity = RecommendationType.ROUTINE_FOLLOW_UP, "low"
        reasoning = "The ANC is above the common adult neutropenia threshold. Routine follow-up is reasonable if you feel well."
        actions = ["Discuss the full CBC and any symptoms at your routine healthcare visit."]
    return {
        "recommendation": recommendation.value, "confidence": 0,
        "reasoning": reasoning, "suggested_actions": actions,
        "anc_value": value, "anc_unit": anc["anc_unit"], "anc_source": anc["source"],
        "severity": severity, "review_required": True,
    }


def get_recommendation(parsed_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Rule-based recommendation engine.
    Analyzes parsed medical data and determines the appropriate recommendation.
    """
    if parsed_data.get("review_required"):
        return _vision_anc_recommendation(parsed_data["anc_extraction"])
    severity = parsed_data.get("severity", "low").lower()
    conditions = parsed_data.get("conditions", [])
    symptoms = parsed_data.get("symptoms", [])
    test_results = parsed_data.get("test_results", [])
    
    # Critical keywords that indicate hospital admission
    critical_keywords = [
        "severe", "critical", "emergency", "urgent", "acute",
        "heart attack", "stroke", "pneumonia", "sepsis", "infection",
        "high fever", "chest pain", "difficulty breathing", "unconscious",
        "blood pressure", "bp", "heart rate", "pulse", "surgery"
    ]
    
    # Moderate keywords that indicate doctor visit
    moderate_keywords = [
        "moderate", "abnormal", "elevated", "increased", "decreased",
        "pain", "discomfort", "infection", "inflammation", "fever",
        "consult", "follow up", "examination", "test results"
    ]
    
    # Check severity level
    is_critical = severity in ["critical", "high"]
    is_moderate = severity == "moderate"
    
    # Check conditions and symptoms for critical indicators
    all_text = " ".join(conditions + symptoms + test_results).lower()
    
    critical_found = any(keyword in all_text for keyword in critical_keywords)
    moderate_found = any(keyword in all_text for keyword in moderate_keywords)
    
    # Decision logic
    if is_critical or critical_found:
        recommendation = RecommendationType.ADMISSION
        reasoning = "Based on the severity and critical indicators in your report, immediate hospital admission is recommended."
        suggested_actions = [
            "Seek immediate medical attention at the nearest hospital",
            "Call emergency services if symptoms worsen",
            "Do not delay treatment",
            "Inform family members about your condition"
        ]
        confidence = 0.85
    elif is_moderate or moderate_found:
        recommendation = RecommendationType.DOCTOR_VISIT
        reasoning = "Your medical report indicates moderate concerns that require professional medical consultation."
        suggested_actions = [
            "Schedule an appointment with your doctor as soon as possible",
            "Bring this report to your consultation",
            "Follow any prescribed medication or treatment plan",
            "Monitor your symptoms and report any changes"
        ]
        confidence = 0.75
    else:
        recommendation = RecommendationType.HOME_MEDICATION
        reasoning = "Based on your report, the condition appears manageable with appropriate home care and medication."
        suggested_actions = [
            "Follow the recommended medication schedule",
            "Rest and maintain good hydration",
            "Monitor your symptoms",
            "Contact a healthcare provider if symptoms persist or worsen"
        ]
        confidence = 0.65

    if parsed_data.get("anc_extraction").get("status") == "success":
        anc_value = parsed_data.get("anc_extraction", None).get("anc_value", None)
    else:
        anc_value = None

    return {
        "recommendation": recommendation.value,
        "confidence": confidence,
        "reasoning": reasoning,
        "suggested_actions": suggested_actions,
        "anc_value": anc_value,
        "anc_unit": "cells/µL" if anc_value is not None else None,
        "anc_source": (parsed_data.get("anc_extraction") or {}).get("source", "reported") if anc_value is not None else None,
        "severity": parsed_data.get("severity", "low")
    }
