# 004. Evaluate known blockers before evidence sufficiency

A risk blocker or a detected direct duplicate returns NO-GO even when the corpus has too few independent sources for weighted scoring. A matched blocker supplies a concrete reason to stop. A detected direct duplicate supplies a product name and URL. Neither decision depends on having enough evidence to score all six dimensions.

The verdict checks risk first, then duplicates, then evidence sufficiency, and then feasibility. When there is no decisive blocker and the run lacks three cited records across two platforms, it returns INSUFFICIENT EVIDENCE. A detected direct duplicate fails the duplicate gate. For other reported duplicates, the existing differentiation exception still applies at a score of 3 or higher.

These checks use phrase matching and term overlap, so the decision should show the detected blocker or named product and URL for review.

Evidence sufficiency measures whether a run can support an overall score. Applying that gate first would hide an already identified blocker behind INSUFFICIENT EVIDENCE and leave the student without the reason to stop.
