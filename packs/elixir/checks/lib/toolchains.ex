defmodule Adherence.Toolchains do
  @moduledoc """
  Which Elixir and which Erlang/OTP a job of a workflow has, and which ones the project
  itself names.

  They come from `erlef/setup-beam`, from an image such as `hexpm/elixir:1.18.4-erlang-27.3.4`,
  or from a file such as `.tool-versions` that an action reads.
  """

  alias Adherence.{Paths, Repository, Workflows}

  @version_files ~w(.tool-versions mise.toml .mise.toml)

  @doc """
  What a job names, as `%{elixir: versions, otp: versions, strict?: .., line: ..}`. The
  versions are a list of texts, `:none` when the job does not say, or `:unknown`. Nil when
  nothing in the job says anything.
  """
  def of_job(job, gates) do
    Enum.find_value(job.uses, &of_action(&1, job, gates)) || of_image(job)
  end

  defp of_action(%{name: name, inputs: inputs, line: line}, job, gates) do
    cond do
      name =~ ~r/\A(?:erlef|erlang-solutions|actions)\/setup-(?:beam|elixir)@/ ->
        strict? = inputs["version-type"] == "strict"
        file = inputs["version-file"]

        named =
          if file, do: from_file(gates, Paths.join("", file)), else: %{elixir: :none, otp: :none}

        %{
          elixir: input(inputs["elixir-version"], job) || named.elixir,
          otp: input(inputs["otp-version"], job) || named.otp,
          strict?: strict?,
          line: line
        }

      name =~ ~r/\A(?:jdx\/mise-action|asdf-vm\/actions\/install)@/ ->
        gates |> of_project() |> Map.merge(%{strict?: name =~ "asdf", line: line})

      true ->
        nil
    end
  end

  defp input(nil, _job), do: nil
  defp input(text, job), do: Workflows.possible(text, job)

  defp of_image(%{container: nil}), do: nil

  defp of_image(%{container: image, line: line}) do
    case Regex.run(
           ~r/(?:\A|\/)elixir:(\d[\w.]*(?:-rc\.\d+)?)(?:-(?:erlang|otp)-(\d[\d.]*))?/,
           image
         ) do
      [_all, elixir, otp] -> %{elixir: [elixir], otp: [otp], strict?: true, line: line}
      [_all, elixir] -> %{elixir: [elixir], otp: :none, strict?: true, line: line}
      nil -> %{elixir: :unknown, otp: :unknown, strict?: true, line: line}
    end
  end

  @doc "The versions that a file of the project names, near the project or above it."
  def of_project(gates) do
    folders = Enum.uniq([gates.repository.project, ""])
    paths = for folder <- folders, name <- @version_files, do: Paths.join(folder, name)

    case Enum.find(paths, &Repository.exists?(gates.repository, &1)) do
      nil -> %{elixir: :none, otp: :none, file: nil}
      path -> gates |> from_file(path) |> Map.put(:file, path)
    end
  end

  defp from_file(gates, path) do
    case path && Repository.read(gates.repository, path) do
      nil -> %{elixir: :unknown, otp: :unknown}
      text -> %{elixir: named(text, "elixir"), otp: named(text, "erlang")}
    end
  end

  # `elixir 1.18.4-otp-27`, or `elixir = "1.18.4"`.
  defp named(text, tool) do
    case Regex.run(~r/^\s*"?#{tool}"?(?:\s+|\s*=\s*)"?([^\s"#]+)"?/m, text) do
      [_all, version] -> [version]
      nil -> :none
    end
  end

  @doc "`1.18.4` for `v1.18.4-otp-27`."
  def bare(version), do: String.replace(version, ~r/\Av|\AOTP-|-otp-\d+\z/, "")

  @doc "Is it one release of Elixir?"
  def exact_elixir?(version), do: bare(version) =~ ~r/\A\d+\.\d+\.\d+(?:-(?:rc|dev)[.\d]*)?\z/

  @doc """
  Is it one release of Erlang/OTP? `27.2` is one only where a version is taken as it is
  written. Elsewhere it stands for the newest `27.2.x`.
  """
  def exact_otp?(version, strict?) do
    parts = version |> bare() |> String.replace(~r/-rc.*\z/, "") |> String.split(".")
    numbers? = Enum.all?(parts, &(&1 =~ ~r/\A\d+\z/))
    numbers? and length(parts) >= if(strict?, do: 2, else: 3)
  end
end
