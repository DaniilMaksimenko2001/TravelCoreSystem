using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public sealed class BookingRow
    {
        public BookingDto Booking { get; init; } = null!;
        public int Id => Booking.Id;
        public string ClientName { get; init; } = "";
        public string Destination { get; init; } = "";
        public DateTime BookingDate => Booking.CreatedAt;
        public DateTime? StartDate { get; init; }
        public string Status => Booking.Status;
        public string CurrentStep => Booking.CurrentStep;
        public bool IsCompleted =>
            Status is "completed" or "cancelled" or "expired";
        public bool CanOpenWorkflow => BookingWorkflowNavigation.CanOpen(Booking);
        public bool CanViewResult =>
            Status is "cancelled" or "completed" or "expired";
        public bool CanCancel =>
            Status is "draft" or "visa_pending" or "awaiting_payment" or "confirmed";
    }

    public partial class BookingsPage : Page
    {
        private List<BookingRow> _allRows = new();
        private Dictionary<int, string> _clientNames = new();
        private Dictionary<int, TourDto> _toursById = new();

        public BookingsPage()
        {
            InitializeComponent();
        }

        private async void Page_Loaded(object sender, RoutedEventArgs e) =>
            await LoadBookingsAsync();

        private async void Refresh_Click(object sender, RoutedEventArgs e) =>
            await LoadBookingsAsync();

        private async Task LoadBookingsAsync()
        {
            Progress.Visibility = Visibility.Visible;
            RefreshButton.IsEnabled = false;
            AddButton.IsEnabled = false;
            SearchBox.IsEnabled = false;
            ErrorBanner.Visibility = Visibility.Collapsed;

            try
            {
                var bookingsTask = BookingWizardService.GetAllBookings();
                var clientsTask = ClientsService.GetAllAsync();
                var toursTask = ToursService.GetAllAsync();
                await Task.WhenAll(bookingsTask, clientsTask, toursTask);

                _clientNames = clientsTask.Result.ToDictionary(c => c.Id, c => c.FullName);
                _toursById = toursTask.Result.ToDictionary(t => t.Id);
                _allRows = bookingsTask.Result
                    .Select(CreateRow)
                    .OrderByDescending(row => row.Id)
                    .ToList();
                ApplyFilter();
                StatusText.Text = $"Загружено бронирований: {_allRows.Count}";
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
            finally
            {
                Progress.Visibility = Visibility.Collapsed;
                RefreshButton.IsEnabled = true;
                AddButton.IsEnabled = true;
                SearchBox.IsEnabled = true;
            }
        }

        private BookingRow CreateRow(BookingDto booking)
        {
            var clientName = _clientNames.TryGetValue(booking.OrganizerClientId, out var name)
                ? name
                : $"Клиент #{booking.OrganizerClientId}";
            var destination = _toursById.TryGetValue(booking.TourId, out var tour)
                ? tour.Name
                : "—";

            return new BookingRow
            {
                Booking = booking,
                ClientName = clientName,
                Destination = destination,
                StartDate = booking.DepartureDate?.ToDateTime(TimeOnly.MinValue)
                    ?? (tour == null ? null : tour.StartDate.ToDateTime(TimeOnly.MinValue))
            };
        }

        private void ApplyFilter()
        {
            var query = SearchBox.Text.Trim();
            var filtered = _allRows
                .Where(row => query.Length == 0 ||
                    row.ClientName.Contains(query, StringComparison.OrdinalIgnoreCase) ||
                    row.Destination.Contains(query, StringComparison.OrdinalIgnoreCase) ||
                    row.Status.Contains(query, StringComparison.OrdinalIgnoreCase) ||
                    (row.Status == "cancelled" &&
                     "canceled".Contains(query, StringComparison.OrdinalIgnoreCase)))
                .ToList();
            var inProgress = filtered.Where(row => !row.IsCompleted).ToList();
            var completed = filtered.Where(row => row.IsCompleted).ToList();

            InProgressGrid.ItemsSource = inProgress;
            CompletedGrid.ItemsSource = completed;
            ClearSelections();
            InProgressEmptyState.Visibility = inProgress.Count == 0
                ? Visibility.Visible
                : Visibility.Collapsed;
            CompletedEmptyState.Visibility = completed.Count == 0
                ? Visibility.Visible
                : Visibility.Collapsed;
            TotalCountText.Text = _allRows.Count.ToString();
            PendingCountText.Text = _allRows.Count(row => !row.IsCompleted).ToString();
            FilteredCountText.Text = filtered.Count.ToString();
        }

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (IsLoaded)
                ApplyFilter();
        }

        private void DataGrid_PreviewMouseWheel(
            object sender,
            System.Windows.Input.MouseWheelEventArgs e)
        {
            if (sender is not DataGrid grid) return;

            var gridScrollViewer = FindVisualChild<ScrollViewer>(grid);
            var canScrollGrid = gridScrollViewer != null &&
                gridScrollViewer.ScrollableHeight > 0 &&
                (e.Delta > 0
                    ? gridScrollViewer.VerticalOffset > 0
                    : gridScrollViewer.VerticalOffset < gridScrollViewer.ScrollableHeight);
            if (canScrollGrid) return;

            BookingsScrollViewer.ScrollToVerticalOffset(
                BookingsScrollViewer.VerticalOffset - e.Delta);
            e.Handled = true;
        }

        private static T? FindVisualChild<T>(DependencyObject parent)
            where T : DependencyObject
        {
            for (var index = 0; index < VisualTreeHelper.GetChildrenCount(parent); index++)
            {
                var child = VisualTreeHelper.GetChild(parent, index);
                if (child is T match) return match;
                var descendant = FindVisualChild<T>(child);
                if (descendant != null) return descendant;
            }
            return null;
        }

        private void Add_Click(object sender, RoutedEventArgs e) =>
            NavigationService?.Navigate(new AddBookingPage());

        private void InProgressGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            if (InProgressGrid.SelectedItem != null)
                CompletedGrid.SelectedItem = null;
            UpdateActionButtons();
        }

        private void CompletedGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            if (CompletedGrid.SelectedItem != null)
                InProgressGrid.SelectedItem = null;
            UpdateActionButtons();
        }

        private void ClearSelections()
        {
            InProgressGrid.SelectedItem = null;
            CompletedGrid.SelectedItem = null;
            UpdateActionButtons();
        }

        private void UpdateActionButtons()
        {
            var inProgress = InProgressGrid.SelectedItem as BookingRow;
            var completed = CompletedGrid.SelectedItem as BookingRow;
            InProgressEditButton.IsEnabled = inProgress?.CanOpenWorkflow == true;
            InProgressRefreshButton.IsEnabled = inProgress != null;
            CompletedViewButton.IsEnabled = completed?.CanViewResult == true;
            CompletedCancelButton.IsEnabled = completed?.CanCancel == true;
        }

        private async void RefreshSelected_Click(object sender, RoutedEventArgs e)
        {
            if (InProgressGrid.SelectedItem is not BookingRow row)
                return;

            InProgressRefreshButton.IsEnabled = false;
            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);
                ReplaceRow(booking);
                ErrorBanner.Visibility = Visibility.Collapsed;
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
            finally
            {
                UpdateActionButtons();
            }
        }

        private async void EditSelected_Click(object sender, RoutedEventArgs e) =>
            await OpenForEditAsync();

        private async void InProgressGrid_DoubleClick(object sender, System.Windows.Input.MouseButtonEventArgs e) =>
            await OpenForEditAsync();

        private async Task OpenForEditAsync()
        {
            if (InProgressGrid.SelectedItem is not BookingRow row ||
                !row.CanOpenWorkflow)
                return;

            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);
                if (!BookingWorkflowNavigation.CanOpen(booking))
                {
                    ShowError(BookingWorkflowNavigation.GetUnavailableReason(booking));
                    ReplaceRow(booking);
                    return;
                }

                BookingWorkflowNavigation.Open(NavigationService, booking);
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
        }

        private async void ViewSelected_Click(object sender, RoutedEventArgs e) =>
            await ViewSelectedResultAsync();

        private async void CompletedGrid_DoubleClick(object sender, System.Windows.Input.MouseButtonEventArgs e) =>
            await ViewSelectedResultAsync();

        private async Task ViewSelectedResultAsync()
        {
            if (CompletedGrid.SelectedItem is not BookingRow row || !row.CanViewResult)
                return;

            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);
                if (booking.Status is not ("cancelled" or "completed" or "expired"))
                {
                    ShowError(
                        "Результат доступен только для завершённой, отменённой " +
                        "или истёкшей брони.");
                    ReplaceRow(booking);
                    return;
                }

                NavigationService?.Navigate(new AddBookingPage(booking, readOnly: true));
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
        }

        private async void CancelSelected_Click(object sender, RoutedEventArgs e)
        {
            if (CompletedGrid.SelectedItem is not BookingRow row || !row.CanCancel)
                return;

            var answer = MessageBox.Show(
                $"Отменить бронирование №{row.Id}?",
                "Подтверждение отмены",
                MessageBoxButton.YesNo,
                MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes)
                return;

            CompletedCancelButton.IsEnabled = false;
            try
            {
                await BookingWizardService.CancelBookingAsync(row.Id);
                await LoadBookingsAsync();
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
            finally
            {
                UpdateActionButtons();
            }
        }

        private void ReplaceRow(BookingDto booking)
        {
            _allRows.RemoveAll(row => row.Id == booking.Id);
            _allRows.Add(CreateRow(booking));
            _allRows = _allRows.OrderByDescending(row => row.Id).ToList();
            ApplyFilter();
        }

        private void ShowError(Exception ex)
        {
            if (ApiErrors.IsUnauthorized(ex))
                return;

            ShowError(ApiErrors.Describe(ex));
        }

        private void ShowError(string message)
        {
            ErrorText.Text = message;
            ErrorBanner.Visibility = Visibility.Visible;
        }
    }
}
