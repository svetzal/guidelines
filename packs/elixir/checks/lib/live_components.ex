defmodule Adherence.LiveComponents do
  @moduledoc "Has each LiveComponent a state or events that a function component cannot have?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, SourceModule, Verdict, Workspace}

  # What only a component with a process behind it has.
  @own ~w(handle_async handle_event mount update update_many)

  @impl true
  def check(workspace, _config) do
    components =
      for module <- Workspace.running_modules(workspace),
          SourceModule.uses?(module, ["Phoenix.LiveComponent"]) and
            SourceModule.defines?(module, "render"),
          do: module

    if components == [],
      do: Verdict.not_applicable(%{live_components: 0}, ["the project has no LiveComponent"]),
      else: judge(components)
  end

  defp judge(components) do
    idle = for module <- components, not own?(module), do: finding(module)

    Judgement.of(
      %{live_components: length(components), without_state_or_events: idle},
      [
        {idle,
         "LiveComponent(s) only draw: they have no state, no update and no event of their own"}
      ],
      "each of the #{length(components)} LiveComponent(s) has a state, an update or an event of its own",
      "Whether that needs a component of its own is for a reader to judge."
    )
  end

  defp own?(module), do: Enum.any?(@own, &SourceModule.defines?(module, &1))

  defp finding(module), do: %{where: module.file.path, module: module.name}
end
