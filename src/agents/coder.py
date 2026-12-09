"""
Coder Agent module for generating LaTeX code.
"""

from src.agents.base import AgentFactory
from src.config import Config
from src.prompts.coder_prompts import get_coder_prompt


class CoderAgent:
    """
    Agent responsible for generating LaTeX code based on filtered professional data.
    """

    def __init__(
        self,
        model_name: str = Config.CODER_MODEL,
        think: bool = Config.CODER_THINK,
    ):
        """
        Initializes the CoderAgent with a specified model and thinking mode.
        """
        self.model_name = model_name
        self.think = think
        self.llm = AgentFactory.create_agent()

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
            f"(LaTeX Generation | {mode_label})"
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
        if keep_alive in (0, 0.0, "0", "0s"):
            print(f"\n🧹 {self.model_name} removed from RAM. Process Finished.")
        else:
            print(
                f"\n♨️ {self.model_name} kept warm in RAM "
                f"(keep_alive={keep_alive}). Process Finished."
            )

        return final_latex
