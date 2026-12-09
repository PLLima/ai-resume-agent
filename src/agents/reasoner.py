"""
Reasoner Agent module for selecting relevant professional data.
"""

from typing import Any

from src.agents.base import AgentFactory
from src.config import Config
from src.prompts.reasoner_prompts import get_reasoner_prompt


class ReasonerAgent:
    """
    Agent responsible for reasoning and filtering professional data based on a job description.
    """

    def __init__(
        self,
        model_name: str = Config.REASONER_MODEL,
        think: bool = Config.REASONER_THINK,
    ):
        self.model_name = model_name
        self.think = think
        self.llm = AgentFactory.create_agent()

    def analyze_and_filter(
        self,
        job_description: str,
        professional_data: dict[str, Any],
        strategy: str = "targeted_resume",
        document_type: str = "resume",
        target_language: str = "en",
        keep_alive: float | str | None = 0,
    ) -> str:
        """
        Analyzes the job description and professional data to filter relevant experiences.
        """
        mode_label = "thinking ON" if self.think else "thinking OFF"
        print(
            f"🧠 STARTING STAGE 1: {self.model_name} "
            f"(Reasoning and Selection | {mode_label})"
        )
        print(f"Loading {self.model_name} into RAM (This might take a few seconds)...")

        prompt = get_reasoner_prompt(
            job_description=job_description,
            professional_data=professional_data,
            strategy=strategy,
            document_type=document_type,
            target_language=target_language,
        )

        filtered_content = self.llm.generate(
            prompt=prompt,
            model_name=self.model_name,
            think=self.think,
            keep_alive=keep_alive,
        )

        print(f"\n✅ {self.model_name} summary completed:\n", filtered_content)
        if keep_alive in (0, 0.0, "0", "0s"):
            print(f"\n🧹 {self.model_name} removed from RAM.\n")
        else:
            print(
                f"\n♨️ {self.model_name} kept warm in RAM for Stage 2 "
                f"(keep_alive={keep_alive}).\n"
            )

        return filtered_content
