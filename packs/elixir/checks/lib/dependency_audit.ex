defmodule Adherence.DependencyAudit do
  @moduledoc """
  Does something that runs by itself stop for a dependency with a known vulnerability?

  Vulnerabilities become known while the code stays the same. So a workflow that only the
  clock starts counts here.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Commands, Gates, GateVerdict, MixFile, Repository, Verdict}

  @other_audits ~w(grype osv-scanner snyk trivy)
  @leaves_out ~w(--ignore-advisory-ids --ignore-file --ignore-package-names)

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)
    lock = Repository.in_project(gates.repository, "mix.lock")

    if gates.mix_file != nil and MixFile.deps(gates.mix_file) == [] and
         not Repository.exists?(gates.repository, lock),
       do: Verdict.not_applicable(%{dependencies: 0}, ["mix.exs names no dependency"]),
       else: judge(workspace, gates)
  end

  defp judge(workspace, gates) do
    audits? = &(&1.task == "deps.audit")
    {counted, lost} = GateVerdict.runs(gates, audits?, schedule: true)
    {others, _} = GateVerdict.runs(gates, &other_audit?/1, schedule: true)
    others = if counted == [], do: others, else: []
    lenient = Enum.filter(counted, &Commands.value(&1.arguments, @leaves_out))

    lacks =
      if counted == [] and others == [],
        do: [
          GateVerdict.lack(
            "nothing that runs by itself stops for a finding of `mix deps.audit`",
            lost
          )
        ],
        else: []

    GateVerdict.judge(gates, %{
      runs: counted ++ others,
      lacks: lacks,
      notes:
        if(others == [],
          do: [],
          else: ["the intent asks for `mix deps.audit`, and nothing runs that"]
        ),
      limit:
        "A check cannot tell what the audit finds today, or whether each finding was dealt with.",
      questions: [
        {GateVerdict.places_or_file(gates, others), "other command(s) look for vulnerabilities",
         "`mix hex.audit` does that only with Hex 2.5 or newer. Decide whether this does what `mix deps.audit` would."},
        {GateVerdict.places_or_file(gates, lenient), "audit(s) are told to leave findings out",
         "Look whether each has a low severity and a written reason."},
        GateVerdict.other_projects(workspace, gates, &(audits?.(&1) or other_audit?(&1)))
      ]
    })
  end

  defp other_audit?(%{task: "hex.audit"}), do: true
  defp other_audit?(%{task: nil, arguments: [name | _]}), do: name in @other_audits
  defp other_audit?(_run), do: false
end
