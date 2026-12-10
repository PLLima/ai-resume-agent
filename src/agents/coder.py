"""
Coder Agent module for generating LaTeX code.
"""

from src.agents.base import AgentFactory
from src.config import Config
from src.prompts.coder_prompts import get_coder_prompt, get_coder_retry_prompt


class CoderAgent:
    """
    Agent responsible for generating and repairing LaTeX code based on filtered data.
    """

    def __init__(
        self,
        model_name: str | None = None,
        think: bool | None = None,
        provider: str | None = None,
    ) -> None:
        """
        Initializes the CoderAgent with a specified provider, model, and thinking mode.
        """
        self.provider = Config.resolve_provider(provider)
        self.model_name = model_name or Config.get_stage_model(self.provider, "coder")
        self.think = Config.CODER_THINK if think is None else think
        self.llm = AgentFactory.create_agent(self.provider)

    def generate_latex(
        self,
        filtered_content: str,
        document_type: str = "resume",
        strategy: str = "targeted_resume",
        profile_photo_filename: str | None = None,
        target_language: str = "en",
        keep_alive: float | str | None = 0,
    ) -> str:
        """
        Generates LaTeX code based on the filtered professional data.
        """
        mode_label = "thinking ON" if self.think else "thinking OFF"
        print(
            f"👨‍💻 STARTING STAGE 2: {self.model_name} "
            f"({self.provider} | LaTeX Generation | {mode_label})"
        )
        print(f"Preparing {self.model_name} for LaTeX generation...")

        prompt = get_coder_prompt(
            filtered_content=filtered_content,
            document_type=document_type,
            strategy=strategy,
            profile_photo_filename=profile_photo_filename,
            target_language=target_language,
        )

        final_latex = self.llm.generate(
            prompt=prompt,
            model_name=self.model_name,
            think=self.think,
            keep_alive=keep_alive,
        )

        print(f"\n✅ {self.model_name} LaTeX generation completed.")
        if self.provider == "ollama":
            if keep_alive in (0, 0.0, "0", "0s"):
                print(f"\n🧹 {self.model_name} removed from RAM. Process Finished.")
            else:
                print(
                    f"\n♨️ {self.model_name} kept warm in RAM "
                    f"(keep_alive={keep_alive}). Process Finished."
                )

        return final_latex

    def fix_latex(
        self,
        broken_latex: str,
        error_feedback: str,
        document_type: str = "resume",
        strategy: str = "targeted_resume",
        profile_photo_filename: str | None = None,
        target_language: str = "en",
        page_count: int | None = None,
        keep_alive: float | str | None = 0,
    ) -> str:
        """
        Repairs LaTeX compilation errors or page-overflow issues using compiler feedback.
        """
        mode_label = "thinking ON" if self.think else "thinking OFF"
        print(
            f"🛠️ STARTING LATEX REPAIR: {self.model_name} "
            f"({self.provider} | {mode_label})"
        )

        prompt = get_coder_retry_prompt(
            broken_latex=broken_latex,
            error_feedback=error_feedback,
            document_type=document_type,
            strategy=strategy,
            profile_photo_filename=profile_photo_filename,
            target_language=target_language,
            page_count=page_count,
        )

        repaired_latex = self.llm.generate(
            prompt=prompt,
            model_name=self.model_name,
            think=self.think,
            keep_alive=keep_alive,
        )

        print(f"\n✅ {self.model_name} LaTeX repair completed.")
        return repaired_latex
