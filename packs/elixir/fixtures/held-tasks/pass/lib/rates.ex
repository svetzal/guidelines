defmodule Shop.Rates do
  @moduledoc "Asks for exchange rates without losing hold of the work."

  @limit 5_000

  # A supervisor starts this, and so it supervises the task.
  def start_link(source), do: Task.start_link(fn -> refresh(source) end)

  def refresh(source) do
    Task.Supervisor.start_child(Shop.Tasks, fn -> source.() end)
  end

  # The caller gets a failure of the task, and gives up after a time.
  def ask(source) do
    task = Task.async(source)

    case Task.yield(task, @limit) || Task.shutdown(task, :brutal_kill) do
      {:ok, rates} -> {:ok, rates}
      _ -> {:error, :no_answer}
    end
  end

  def ask_all(sources) do
    sources
    |> Enum.map(&Task.async/1)
    |> Task.await_many(@limit)
  end

  def each(currencies, source) do
    Shop.Tasks
    |> Task.Supervisor.async_stream_nolink(currencies, source, timeout: @limit)
    |> Enum.to_list()
  end

  # It hears of the end of the process.
  def watch(source) do
    pid = spawn(source)
    Process.monitor(pid)
  end

  # A call of another server is not a wait for a task.
  def drain(server), do: GenServer.call(server, :drain, :infinity)
end

defmodule Shop.Importer do
  @moduledoc "Gets the answer of its task as a message."

  use GenServer

  @impl true
  def init(state), do: {:ok, state}

  @impl true
  def handle_cast({:import, file}, state) do
    Task.async(fn -> File.read(file) end)
    {:noreply, state}
  end

  @impl true
  def handle_info({ref, _answer}, state) when is_reference(ref), do: {:noreply, state}
  def handle_info({:DOWN, _ref, :process, _pid, _reason}, state), do: {:noreply, state}
end
